package com.inzwi.skills

import android.content.Context
import android.provider.ContactsContract
import com.inzwi.core.Log
import com.inzwi.core.Text

/** A contact found by spoken name. */
data class Contact(val name: String, val phone: String?, val email: String?)

/** Looks people up in the phone's contacts ("Rudo", "my mum"). Needs READ_CONTACTS. */
class Contacts(private val context: Context) {
    fun find(spoken: String): Contact? {
        val want = spoken.lowercase().trim().removePrefix("my ").trim()
        if (want.isEmpty()) return null
        val all = try { load() } catch (e: SecurityException) {
            Log.w(TAG, "no permission to read contacts"); return null
        }
        all.firstOrNull { it.name.equals(want, true) }?.let { return it }
        all.firstOrNull { it.name.lowercase().split(' ').contains(want) }?.let { return it }
        val best = all.maxByOrNull { Text.similarity(it.name.lowercase(), want) } ?: return null
        return best.takeIf { Text.similarity(it.name.lowercase(), want) >= 0.75 }
    }

    private fun load(): List<Contact> {
        val phones = mutableMapOf<String, String>()
        val names = mutableMapOf<String, String>()
        context.contentResolver.query(ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
            arrayOf(ContactsContract.CommonDataKinds.Phone.CONTACT_ID, ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
                ContactsContract.CommonDataKinds.Phone.NUMBER), null, null, null)?.use { c ->
            while (c.moveToNext()) {
                val id = c.getString(0) ?: continue
                names[id] = c.getString(1).orEmpty()
                phones.putIfAbsent(id, c.getString(2).orEmpty())
            }
        }
        val emails = mutableMapOf<String, String>()
        context.contentResolver.query(ContactsContract.CommonDataKinds.Email.CONTENT_URI,
            arrayOf(ContactsContract.CommonDataKinds.Email.CONTACT_ID, ContactsContract.CommonDataKinds.Email.DISPLAY_NAME,
                ContactsContract.CommonDataKinds.Email.ADDRESS), null, null, null)?.use { c ->
            while (c.moveToNext()) {
                val id = c.getString(0) ?: continue
                names.putIfAbsent(id, c.getString(1).orEmpty())
                emails.putIfAbsent(id, c.getString(2).orEmpty())
            }
        }
        return names.map { (id, name) -> Contact(name, phones[id], emails[id]) }.filter { it.name.isNotBlank() }
    }

    companion object { private const val TAG = "inzwi.contacts" }
}
