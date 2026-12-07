package com.inzwi.brain.online

import com.inzwi.actions.Executor
import com.inzwi.core.ActionPlan
import com.inzwi.core.Actions
import com.inzwi.core.LanguageMode
import com.inzwi.core.Limits
import com.inzwi.core.Log
import com.inzwi.core.ModelTier
import com.inzwi.core.ScreenSnapshot
import com.inzwi.screen.ScreenReader
import java.util.concurrent.locks.ReentrantLock

/**
 * The multi-step agent (port of windows/src/brain/online/agent_loop.py):
 * Plan -> Act -> Observe -> Verify -> Speak, at most [Limits.MAX_AGENT_STEPS] actions per request.
 * A plan the Safety Lock holds ends the run: the app asks the user to Confirm.
 */
class AgentLoop(
    private val agent: ToolAgent,
    private val reader: ScreenReader,
    private val executor: Executor,
    private val aiDrives: () -> Boolean = { true },
    private val settleMs: Long = 900,
) {
    data class Outcome(
        val reply: String,
        val succeeded: Boolean,
        val steps: List<String>,
        val pending: ActionPlan? = null,
        val newLanguage: LanguageMode? = null,
        val tasks: List<Pair<String, Boolean>>? = null,
    )

    /** Background tasks share the screen: one action at a time. */
    val screenLock = ReentrantLock()

    private val deviceActions = setOf(Actions.CLICK, Actions.TYPE, Actions.SCROLL_DOWN, Actions.SCROLL_UP, Actions.HOTKEY, Actions.PRESS_KEY)

    fun run(goal: String, language: LanguageMode, context: String, tier: ModelTier = chooseTier(goal),
            shouldStop: () -> Boolean = { false }, onStep: (Int, ActionPlan) -> Unit = { _, _ -> }): Outcome {
        val thread = agent.start(goal, tier, language, context)
        val steps = mutableListOf<String>()
        var result: String? = null
        for (step in 1..Limits.MAX_AGENT_STEPS) {
            if (shouldStop()) return Outcome("Okay, I've stopped.", false, steps)
            val snap = capture()
            val next = try { agent.next(thread, snap, result) } catch (e: Exception) {
                Log.e(TAG, "agent failed", e)
                return Outcome("", false, steps + "agent -> FAILED: ${e.message}")
            }
            when (next) {
                is ToolAgent.Step.Final -> return Outcome(next.reply, true, steps, newLanguage = next.newLanguage, tasks = next.tasks)
                is ToolAgent.Step.Act -> {
                    val plan = next.plan
                    if (!aiDrives() && plan.action in deviceActions) {
                        return Outcome("In this mode I don't tap for you. Say 'show numbers' to tap by voice, or 'you take over' and I'll do it.",
                            false, steps)
                    }
                    onStep(step, plan)
                    val r = screenLock.withLockDo { executor.execute(plan) }
                    if (r.blockedBySafetyLock) {
                        steps += "${plan.action} -> held by the Safety Lock"
                        val say = listOf(plan.reply, r.message).filter { it.isNotBlank() }.joinToString(" ")
                        return Outcome(say, true, steps, pending = executor.pending)
                    }
                    steps += "${plan.action}${plan.elementId?.let { " $it" } ?: ""}${plan.textInput?.let { " '$it'" } ?: ""} -> " +
                        if (r.executed) "ok" else "FAILED: ${r.message}"
                    result = if (r.executed) "Done: ${r.message.ifBlank { plan.action }}." else "FAILED: ${r.message}"
                    if (plan.action != Actions.WAIT) Thread.sleep(settleMs)
                }
            }
        }
        return Outcome("This is taking more steps than I expected. Here's where we are: ${capture()?.windowTitle ?: "unknown"}. Shall I keep going?",
            false, steps)
    }

    private fun capture(): ScreenSnapshot? = if (reader.available) screenLock.withLockDo { reader.capture() } else null

    private inline fun <T> ReentrantLock.withLockDo(block: () -> T): T { lock(); try { return block() } finally { unlock() } }

    companion object {
        private const val TAG = "inzwi.loop"
        private val DEEP = Regex("\\b(summari[sz]e|explain|compare|plan|why|analy[sz]e|write (?:an?|the) (?:email|essay|letter|report))\\b", RegexOption.IGNORE_CASE)

        fun chooseTier(text: String): ModelTier = if (DEEP.containsMatchIn(text)) ModelTier.REASONING else ModelTier.FAST
    }
}
