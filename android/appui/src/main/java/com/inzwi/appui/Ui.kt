package com.inzwi.appui

import android.Manifest
import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

/** Black and white, large, high contrast: the same look as the Windows HUD. */
internal object Ui {
    const val BLACK = Color.BLACK
    const val WHITE = Color.WHITE

    /** The runtime permissions Inzwi asks for (hearing, contacts, calls, texts, the camera). */
    val PERMISSIONS = listOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.READ_CONTACTS,
        Manifest.permission.CALL_PHONE, Manifest.permission.SEND_SMS, Manifest.permission.CAMERA)

    fun dp(ctx: Context, v: Int) = (v * ctx.resources.displayMetrics.density).toInt()

    fun text(ctx: Context, size: Float, bold: Boolean = false, live: Boolean = false) = TextView(ctx).apply {
        setTextColor(WHITE)
        textSize = size
        if (bold) setTypeface(typeface, Typeface.BOLD)
        setPadding(dp(ctx, 4), dp(ctx, 6), dp(ctx, 4), dp(ctx, 6))
        if (live) accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
    }

    fun button(ctx: Context, label: String, inverted: Boolean = false, onClick: () -> Unit) = Button(ctx).apply {
        text = label
        isAllCaps = false
        textSize = 22f
        setTextColor(if (inverted) BLACK else WHITE)
        background = GradientDrawable().apply {
            setColor(if (inverted) WHITE else BLACK)
            setStroke(dp(ctx, 3), WHITE)
            cornerRadius = dp(ctx, 18).toFloat()
        }
        minHeight = dp(ctx, 72)
        setOnClickListener { onClick() }
    }

    fun column(ctx: Context) = LinearLayout(ctx).apply {
        orientation = LinearLayout.VERTICAL
        setBackgroundColor(BLACK)
        setPadding(dp(ctx, 16), dp(ctx, 16), dp(ctx, 16), dp(ctx, 16))
        gravity = Gravity.TOP
    }

    /** Keep content clear of the status bar and the gesture bar (Android 15 draws apps edge to edge). */
    fun <T : View> edgeSafe(view: T): T = view.apply {
        setOnApplyWindowInsetsListener { v, insets ->
            @Suppress("DEPRECATION")
            v.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop, insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
            insets
        }
    }

    fun row(ctx: Context) = LinearLayout(ctx).apply { orientation = LinearLayout.HORIZONTAL }

    fun matchWrap() = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT)
        .apply { topMargin = 12 }
}
