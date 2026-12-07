package com.inzwi.skills

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.telephony.SmsManager
import com.inzwi.actions.Apps
import com.inzwi.actions.Executor
import com.inzwi.core.ActionPlan
import com.inzwi.core.Actions
import com.inzwi.core.ExecutionResult
import com.inzwi.core.Log
import com.inzwi.screen.Describe
import com.inzwi.screen.ScreenReader

/**
 * Whole jobs for one app, one class each (the Android twin of windows/src/skills).
 * They run AFTER the Safety Lock: the app layer registers them as executor handlers, so the
 * executor holds each plan until the user says Confirm.
 */
class Phone(private val context: Context, private val contacts: Contacts, private val apps: Apps) {
    /** Who a call / text goes to: a number as said, or a contact's number. */
    fun number(who: String): Pair<String, String>? {
        val digits = who.filter { it.isDigit() || it == '+' }
        if (digits.length >= 6) return who to digits
        val c = contacts.find(who) ?: return null
        return c.name to (c.phone ?: return null)
    }

    fun call(plan: ActionPlan): ExecutionResult {
        val (name, num) = number(plan.textInput.orEmpty()) ?: return ExecutionResult(false, message = "I couldn't find a number for ${plan.textInput}")
        val ok = apps.start(Intent(Intent.ACTION_CALL, Uri.parse("tel:$num"))) ||
            apps.start(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$num")))
        return ExecutionResult(ok, message = if (ok) "calling $name" else "I couldn't start the call")
    }

    /** text_input = who, email.body (or reply) = the message. */
    fun sms(plan: ActionPlan): ExecutionResult {
        val (name, num) = number(plan.textInput.orEmpty()) ?: return ExecutionResult(false, message = "I couldn't find a number for ${plan.textInput}")
        val body = plan.email?.get("body") ?: return ExecutionResult(false, message = "there's no message to send")
        return try {
            @Suppress("DEPRECATION")
            val sms = if (android.os.Build.VERSION.SDK_INT >= 31) context.getSystemService(SmsManager::class.java) else SmsManager.getDefault()
            sms.sendMultipartTextMessage(num, null, sms.divideMessage(body), null, null)
            ExecutionResult(true, message = "sent the text to $name")
        } catch (e: Exception) {
            Log.w("inzwi.phone", "sms failed: ${e.message}")
            val ok = apps.start(Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:$num")).putExtra("sms_body", body))
            ExecutionResult(ok, message = if (ok) "the message is ready in Messages; say 'tap send'" else "I couldn't send the text")
        }
    }
}

/** Gmail: fills a draft through Android's share intent, then taps Send once the user confirmed. */
class Gmail(
    private val contacts: Contacts,
    private val apps: Apps,
    private val reader: ScreenReader,
    private val executor: Executor,
) {
    fun address(who: String): String? =
        if ('@' in who) who.trim() else contacts.find(who)?.email

    fun send(plan: ActionPlan): ExecutionResult {
        val mail = plan.email ?: return ExecutionResult(false, message = "there's no email to send")
        val to = address(mail["to"].orEmpty()) ?: return ExecutionResult(false, message = "I couldn't find an email address for ${mail["to"]}")
        val intent = Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:"))
            .putExtra(Intent.EXTRA_EMAIL, arrayOf(to))
            .putExtra(Intent.EXTRA_SUBJECT, mail["subject"].orEmpty())
            .putExtra(Intent.EXTRA_TEXT, mail["body"].orEmpty())
            .setPackage(GMAIL)
        if (!apps.start(intent) && !apps.start(intent.setPackage(null))) return ExecutionResult(false, message = "I couldn't open Gmail")
        // Wait for the draft, then tap Send (the user has already confirmed through the Safety Lock).
        repeat(10) {
            Thread.sleep(700)
            val snap = reader.capture()
            val send = snap.elements.firstOrNull { it.clickable && it.name.equals("Send", true) } ?: Describe.find(snap, "send")
            if (send != null && snap.packageName == GMAIL) {
                val r = executor.click(send.id)
                return if (r.executed) ExecutionResult(true, message = "sent the email to $to")
                else ExecutionResult(false, message = "the draft is open, but I couldn't tap Send")
            }
        }
        return ExecutionResult(false, message = "the draft is open in Gmail; say 'tap send' to send it")
    }

    companion object { const val GMAIL = "com.google.android.gm" }
}

/** Registers every skill on the executor (called by the app layer). */
fun Executor.registerSkills(phone: Phone, gmail: Gmail) {
    handlers[Actions.CALL] = phone::call
    handlers[Actions.SEND_SMS] = phone::sms
    handlers[Actions.SEND_EMAIL] = gmail::send
}
