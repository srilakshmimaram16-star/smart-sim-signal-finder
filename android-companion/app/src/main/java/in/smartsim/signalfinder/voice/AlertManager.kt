package `in`.smartsim.signalfinder.voice

import android.content.Context
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.speech.tts.TextToSpeech
import java.util.Locale

/**
 * Handles multilingual TextToSpeech (te-IN, en-IN, hi-IN), audio chime, and vibration
 * when verified cellular service is detected for the selected SIM.
 */
class AlertManager(private val context: Context) : TextToSpeech.OnInitListener {
    private var tts: TextToSpeech? = TextToSpeech(context.applicationContext, this)
    private var ready = false
    private var currentLocale: Locale = Locale("en", "IN")

    override fun onInit(status: Int) {
        ready = (status == TextToSpeech.SUCCESS)
        if (ready) {
            setLanguage("en")
        }
    }

    fun setLanguage(langCode: String): Boolean {
        currentLocale = when (langCode) {
            "te" -> Locale("te", "IN")
            "hi" -> Locale("hi", "IN")
            else -> Locale("en", "IN")
        }
        val engine = tts ?: return false
        if (!ready) return false
        val res = engine.setLanguage(currentLocale)
        return res != TextToSpeech.LANG_MISSING_DATA && res != TextToSpeech.LANG_NOT_SUPPORTED
    }

    fun announceSignalDetected(operatorName: String, networkType: String?, langCode: String) {
        playTone()
        vibrateDouble()
        val netLabel = networkType?.replace("_", " ") ?: ""
        val message = when (langCode) {
            "te" -> "సిగ్నల్ గుర్తించబడింది. $operatorName సేవ అందుబాటులో ఉంది. $netLabel"
            "hi" -> "सिग्नल मिल गया है। $operatorName सेवा उपलब्ध है। $netLabel"
            else -> "Signal detected. $operatorName service is active. $netLabel"
        }
        speak(message)
    }

    fun speak(text: String) {
        if (!ready) return
        tts?.speak(text, TextToSpeech.QUEUE_FLUSH, null, "smart_sim_${System.currentTimeMillis()}")
    }

    private fun playTone() {
        try {
            val tg = ToneGenerator(AudioManager.STREAM_NOTIFICATION, 90)
            tg.startTone(ToneGenerator.TONE_PROP_BEEP2, 400)
            tg.release()
        } catch (_: Exception) {
        }
    }

    private fun vibrateDouble() {
        try {
            val pattern = longArrayOf(0, 250, 120, 350)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                val vm = context.getSystemService(VibratorManager::class.java)
                vm?.defaultVibrator?.vibrate(VibrationEffect.createWaveform(pattern, -1))
            } else {
                @Suppress("DEPRECATION")
                val v = context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
                v?.vibrate(VibrationEffect.createWaveform(pattern, -1))
            }
        } catch (_: Exception) {
        }
    }

    fun shutdown() {
        tts?.stop()
        tts?.shutdown()
        tts = null
    }
}
