package com.inzwi.sight

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.ImageFormat
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.media.ImageReader
import android.os.Handler
import android.os.HandlerThread
import com.inzwi.core.Log
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/**
 * One photo from the back camera, no preview on screen (a blind user doesn't need one).
 * Plain Camera2, so the app needs no extra libraries. Blocks the calling thread; never call it on main.
 */
class Camera(private val context: Context) {
    @SuppressLint("MissingPermission")
    fun takePhoto(timeoutS: Long = 8): ByteArray? {
        val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val id = manager.cameraIdList.firstOrNull {
            manager.getCameraCharacteristics(it).get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_BACK
        } ?: manager.cameraIdList.firstOrNull() ?: return null
        val sizes = manager.getCameraCharacteristics(id)
            .get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)?.getOutputSizes(ImageFormat.JPEG) ?: return null
        // ~1-2 MP is plenty for a vision model and keeps the upload small.
        val size = sizes.filter { it.width * it.height <= 2_100_000 }.maxByOrNull { it.width * it.height } ?: sizes.last()

        val thread = HandlerThread("inzwi-camera").apply { start() }
        val handler = Handler(thread.looper)
        val reader = ImageReader.newInstance(size.width, size.height, ImageFormat.JPEG, 2)
        val result = AtomicReference<ByteArray?>(null)
        val done = CountDownLatch(1)
        var device: CameraDevice? = null

        reader.setOnImageAvailableListener({ r ->
            r.acquireLatestImage()?.use { img ->
                val buf = img.planes[0].buffer
                result.set(ByteArray(buf.remaining()).also(buf::get))
            }
            done.countDown()
        }, handler)

        try {
            manager.openCamera(id, object : CameraDevice.StateCallback() {
                override fun onOpened(cam: CameraDevice) {
                    device = cam
                    @Suppress("DEPRECATION")
                    cam.createCaptureSession(listOf(reader.surface), object : CameraCaptureSession.StateCallback() {
                        override fun onConfigured(session: CameraCaptureSession) {
                            val req = cam.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE).apply {
                                addTarget(reader.surface)
                                set(CaptureRequest.CONTROL_MODE, CaptureRequest.CONTROL_MODE_AUTO)
                                set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE)
                                set(CaptureRequest.JPEG_QUALITY, 85.toByte())
                            }.build()
                            // Let auto-exposure settle for a moment before the shot.
                            handler.postDelayed({ runCatching { session.capture(req, null, handler) }.onFailure { done.countDown() } }, 600)
                        }
                        override fun onConfigureFailed(session: CameraCaptureSession) { done.countDown() }
                    }, handler)
                }
                override fun onDisconnected(cam: CameraDevice) { cam.close(); done.countDown() }
                override fun onError(cam: CameraDevice, error: Int) { cam.close(); done.countDown() }
            }, handler)
            done.await(timeoutS, TimeUnit.SECONDS)
        } catch (e: Exception) {
            Log.w("inzwi.camera", "camera failed: ${e.message}")
        } finally {
            runCatching { device?.close() }
            reader.close()
            thread.quitSafely()
        }
        return result.get()
    }
}
