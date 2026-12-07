package com.inzwi.appui

import org.junit.Assert.assertEquals
import org.junit.Test

class SetupFlowTest {
    private val fresh = SetupFacts(permissionsGranted = false, serviceOn = false, hasKey = false, accountsAvailable = true, hasAccount = false)

    @Test fun freshInstallWalksEveryStep() {
        var f = fresh
        assertEquals(SetupStep.PERMISSIONS, SetupFlow.after(SetupStep.LANGUAGE, f))
        f = f.copy(permissionsGranted = true)
        assertEquals(SetupStep.SERVICE, SetupFlow.after(SetupStep.PERMISSIONS, f))
        assertEquals(SetupStep.CREDIT, SetupFlow.after(SetupStep.SERVICE, f))  // skipped the service: still asks for credit
        assertEquals(SetupStep.ACCOUNT, SetupFlow.after(SetupStep.CREDIT, f, SetupFlow.ACCOUNT))
        assertEquals(SetupStep.TOP_UP, SetupFlow.after(SetupStep.ACCOUNT, f))
        assertEquals(SetupStep.DONE, SetupFlow.after(SetupStep.TOP_UP, f))
    }

    @Test fun stepsAlreadyDoneAreSkipped() {
        val ready = fresh.copy(permissionsGranted = true, serviceOn = true, hasKey = true)
        assertEquals(SetupStep.DONE, SetupFlow.after(SetupStep.LANGUAGE, ready))
        assertEquals(SetupStep.CREDIT, SetupFlow.after(SetupStep.LANGUAGE, ready.copy(hasKey = false)))
    }

    @Test fun creditChoices() {
        assertEquals(SetupStep.OWN_KEY, SetupFlow.after(SetupStep.CREDIT, fresh, SetupFlow.OWN))
        assertEquals(SetupStep.DONE, SetupFlow.after(SetupStep.CREDIT, fresh, SetupFlow.LATER))
        assertEquals(SetupStep.CREDIT, SetupFlow.after(SetupStep.CREDIT, fresh.copy(accountsAvailable = false), SetupFlow.ACCOUNT))
        assertEquals(SetupStep.TOP_UP, SetupFlow.after(SetupStep.CREDIT, fresh.copy(hasAccount = true), SetupFlow.ACCOUNT))
    }

    @Test fun topUpStartsWhereItCan() {
        assertEquals(SetupStep.TOP_UP, SetupFlow.topUpStart(fresh.copy(hasAccount = true)))
        assertEquals(SetupStep.ACCOUNT, SetupFlow.topUpStart(fresh))
        assertEquals(SetupStep.CREDIT, SetupFlow.topUpStart(fresh.copy(accountsAvailable = false)))
    }
}
