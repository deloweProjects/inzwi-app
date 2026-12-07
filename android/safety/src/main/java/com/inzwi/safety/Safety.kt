package com.inzwi.safety

import com.inzwi.core.ActionPlan
import com.inzwi.core.Actions
import com.inzwi.core.HIGH_RISK_KEYWORDS
import com.inzwi.core.REDACTED_PLACEHOLDER
import com.inzwi.core.RiskLevel
import com.inzwi.core.SENSITIVE_KEYWORDS
import com.inzwi.core.UIElement

/**
 * Every rule that protects the user, in one place (port of windows/src/safety).
 * Other modules ask; none keeps its own copy.
 */
object Risk {
    val EXTRA_RISK_PHRASES = listOf(
        "confirm purchase", "confirm payment", "purchase", "checkout", "check out", "buy now",
        "place order", "transfer", "sign out", "log out", "restart", "close without saving",
        "publish", "post it", "deregister", "unenroll", "withdraw", "call", "uninstall", "factory reset",
        // Shona
        "tumira", "bvisa", "bhadhara", "dzima", "kubhadhara", "fonera",
        // Ndebele / isiZulu
        "thumela", "susa", "khokha", "cima", "bhadala", "fonela",
    )

    /** Actions that always need the user's Confirm, whatever the model said. */
    val ALWAYS_CONFIRM = setOf(Actions.SEND_EMAIL, Actions.CALL, Actions.SEND_SMS)

    private fun wordStart(word: String) = Regex("\\b" + Regex.escape(word), RegexOption.IGNORE_CASE)
    private val keywordRes = (HIGH_RISK_KEYWORDS + EXTRA_RISK_PHRASES).map(::wordStart)

    /** True if any text contains a Safety Lock keyword ("pay" hits "payment" but not "display"). */
    fun isHighRiskText(vararg texts: String?): Boolean {
        val blob = texts.filterNotNull().joinToString(" ").lowercase()
        if (blob.isBlank()) return false
        return keywordRes.any { it.containsMatchIn(blob) }
    }

    /** The target element's own name says it is irreversible ("Send", "Delete", "Pay now"). */
    fun elementIsRisky(element: UIElement?): Boolean {
        val name = element?.name?.lowercase() ?: return false
        return HIGH_RISK_KEYWORDS.any { name.contains(it) }
    }

    /**
     * The Safety Lock decision: hold this plan until the user says Confirm?
     * The model may raise risk; these checks can only raise it further, never lower it.
     */
    fun needsConfirmation(plan: ActionPlan, element: UIElement?): Boolean {
        if (plan.risk == RiskLevel.HIGH) return true
        if (plan.action in ALWAYS_CONFIRM) return true
        if (plan.action == Actions.CLICK && elementIsRisky(element)) return true
        if (plan.action == Actions.TYPE && plan.pressEnter && elementIsRisky(element)) return true
        return false
    }
}

/** Private fields: Inzwi never types into them, never reads them out, never sends them to a model. */
object Privacy {
    const val REFUSE_TYPING = "For your safety I won't type into a password field. Please type it yourself."

    private val SHORT = setOf("pin", "otp", "cvv", "cvc")
    private val WHOLE_WORD = setOf("card")
    private val EXTRA = listOf("pass\\s*code", "card\\s*(number|no\\b|num)", "credit\\s*card", "security\\s*code")

    val SENSITIVE_RE: Regex = run {
        val parts = (SENSITIVE_KEYWORDS.toSet() + SHORT).map { kw ->
            val k = Regex.escape(kw.lowercase())
            when (kw.lowercase()) {
                in WHOLE_WORD -> "(?<![a-z])$k(?![a-z])"
                in SHORT -> "(?<![a-z])$k"
                else -> k
            }
        } + EXTRA
        Regex(parts.joinToString("|"))
    }

    /** "txtPinCode" -> "txt Pin Code" so word-start matching works on view ids. */
    fun splitCamel(text: String?): String = (text ?: "").replace(Regex("([a-z0-9])([A-Z])"), "$1 $2")

    fun isSensitiveField(name: String?, viewId: String? = "", isPassword: Boolean = false): Boolean {
        if (isPassword) return true
        val hay = "${splitCamel(name)} ${splitCamel(viewId?.substringAfterLast('/'))}".lowercase()
        return SENSITIVE_RE.containsMatchIn(hay)
    }

    /** Never echo the raw name (it may hold the value): "Password field: [REDACTED...]". */
    fun redactedName(name: String?, viewId: String? = ""): String {
        for (source in listOf(name, viewId?.substringAfterLast('/'))) {
            val m = SENSITIVE_RE.find(splitCamel(source).lowercase()) ?: continue
            val word = m.value.split(Regex("\\s+")).joinToString(" ")
            val keyword = if (m.value.length <= 3) word.uppercase() else word.replaceFirstChar { it.uppercase() }
            return "$keyword field: $REDACTED_PLACEHOLDER"
        }
        return REDACTED_PLACEHOLDER
    }

    /** Why Inzwi refuses to type into this element, or null when typing is fine. */
    fun typingRefusal(element: UIElement?): String? = if (element?.isSensitive == true) REFUSE_TYPING else null
}

/** What the Safety Lock says when it holds an action. */
object Lock {
    const val ASK = "Say Confirm to proceed, or Cancel to stop."

    fun holdMessage(what: String): String = "Safety Lock: this will $what. $ASK"

    /** Plain words for what a held plan will do ("tap 'Send'", "call Rudo"). */
    fun describe(plan: ActionPlan, element: UIElement?): String = when (plan.action) {
        Actions.CLICK -> "tap '${element?.name ?: "that"}'"
        Actions.TYPE -> "type into '${element?.name ?: "that field"}'" + if (plan.pressEnter) " and submit it" else ""
        Actions.SEND_EMAIL -> "send an email to ${plan.email?.get("to") ?: "them"}"
        Actions.CALL -> "call ${plan.textInput ?: "that number"}"
        Actions.SEND_SMS -> "text ${plan.textInput ?: "them"}"
        Actions.OPEN_URL -> "open ${plan.textInput ?: "that page"}"
        else -> plan.reply.ifBlank { plan.action.replace('_', ' ') }
    }
}
