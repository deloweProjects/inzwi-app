package com.inzwi.appui

/** The first-run setup steps, in order. */
enum class SetupStep { LANGUAGE, PERMISSIONS, SERVICE, CREDIT, ACCOUNT, OWN_KEY, TOP_UP, DONE }

/** What is already true on this phone; steps that are already done are skipped. */
data class SetupFacts(
    val permissionsGranted: Boolean,
    val serviceOn: Boolean,
    val hasKey: Boolean,
    val accountsAvailable: Boolean,
    val hasAccount: Boolean,
)

/**
 * The setup path as plain logic (no Android), so it can be tested:
 *
 * language -> permissions -> screen access (accessibility service) -> AI credit
 *   credit: "account" -> phone number -> top-up -> done
 *           "own"     -> paste a CAIMEx key -> done
 *           "later"   -> done (Inzwi works offline; "set up Inzwi" by voice comes back here)
 */
object SetupFlow {
    const val ACCOUNT = "account"
    const val OWN = "own"
    const val LATER = "later"

    fun after(step: SetupStep, facts: SetupFacts, choice: String? = null): SetupStep = when (step) {
        SetupStep.LANGUAGE -> firstFrom(SetupStep.PERMISSIONS, facts)
        SetupStep.PERMISSIONS -> firstFrom(SetupStep.SERVICE, facts)
        SetupStep.SERVICE -> firstFrom(SetupStep.CREDIT, facts)
        SetupStep.CREDIT -> when (choice) {
            ACCOUNT -> if (!facts.accountsAvailable) SetupStep.CREDIT else if (facts.hasAccount) SetupStep.TOP_UP else SetupStep.ACCOUNT
            OWN -> SetupStep.OWN_KEY
            else -> SetupStep.DONE
        }
        SetupStep.ACCOUNT -> SetupStep.TOP_UP
        SetupStep.OWN_KEY, SetupStep.TOP_UP, SetupStep.DONE -> SetupStep.DONE
    }

    /** Where "Top up" (Settings, or the voice command) starts: straight to the amounts if there's an account. */
    fun topUpStart(facts: SetupFacts): SetupStep = when {
        facts.hasAccount -> SetupStep.TOP_UP
        facts.accountsAvailable -> SetupStep.ACCOUNT
        else -> SetupStep.CREDIT
    }

    private fun firstFrom(step: SetupStep, f: SetupFacts): SetupStep = when {
        step <= SetupStep.PERMISSIONS && !f.permissionsGranted -> SetupStep.PERMISSIONS
        step <= SetupStep.SERVICE && !f.serviceOn -> SetupStep.SERVICE
        step <= SetupStep.CREDIT && !f.hasKey -> SetupStep.CREDIT
        else -> SetupStep.DONE
    }
}
