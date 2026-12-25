package `in`.smartsim.signalfinder.network

import com.google.gson.Gson
import com.google.gson.JsonObject
import `in`.smartsim.signalfinder.BuildConfig
import `in`.smartsim.signalfinder.data.LocalSignalRecord
import `in`.smartsim.signalfinder.data.SavedCoveragePoint
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.time.Instant
import java.util.concurrent.TimeUnit

/**
 * HTTPS-only client syncing consented, anonymized field measurements and downloading
 * approved area coverage records from the Flask backend.
 */
class BackendClient(
    private val baseUrl: String = BuildConfig.BACKEND_BASE_URL.trimEnd('/')
) {
    private val client = OkHttpClient.Builder()
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .writeTimeout(15, TimeUnit.SECONDS)
        .build()

    private val gson = Gson()
    private val jsonType = "application/json; charset=utf-8".toMediaType()

    fun uploadConsentedMeasurements(records: List<LocalSignalRecord>): Result<Int> {
        if (records.isEmpty()) return Result.success(0)
        if (!baseUrl.startsWith("https://")) {
            return Result.failure(IllegalStateException("Backend URL must use HTTPS."))
        }

        val payloadList = records.map { r ->
            mapOf(
                "anonymous_session_id" to r.anonymousSessionId,
                "operator" to r.operatorName,
                "latitude" to r.latitude,
                "longitude" to r.longitude,
                "gps_accuracy_m" to r.gpsAccuracyMeters,
                "signal_dbm" to r.signalDbm,
                "rsrp_dbm" to r.rsrpDbm,
                "rsrq_db" to r.rsrqDb,
                "network_type" to r.networkType,
                "service_state" to r.serviceState,
                "is_roaming" to r.isRoaming,
                "recorded_at" to r.recordedAtIso,
                "consent_confirmed" to r.consentToUpload
            )
        }
        val body = gson.toJson(mapOf("measurements" to payloadList)).toRequestBody(jsonType)
        val req = Request.Builder()
            .url("$baseUrl/api/measurements/upload")
            .post(body)
            .build()

        return runCatching {
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) {
                    throw IllegalStateException("Upload failed with HTTP ${resp.code}")
                }
                val text = resp.body?.string().orEmpty()
                val json = gson.fromJson(text, JsonObject::class.java)
                json?.get("accepted_pending_moderation")?.asInt ?: 0
            }
        }
    }

    fun fetchSavedCoverage(
        operator: String,
        lat: Double,
        lon: Double,
        radiusMeters: Int = 5000
    ): Result<List<SavedCoveragePoint>> {
        if (!baseUrl.startsWith("https://")) {
            return Result.failure(IllegalStateException("Backend URL must use HTTPS."))
        }
        val url = "$baseUrl/api/coverage/saved?operator=$operator&latitude=$lat&longitude=$lon&radius_m=$radiusMeters"
        val req = Request.Builder().url(url).get().build()

        return runCatching {
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) {
                    throw IllegalStateException("Fetch failed with HTTP ${resp.code}")
                }
                val text = resp.body?.string().orEmpty()
                val json = gson.fromJson(text, JsonObject::class.java)
                val arr = json?.getAsJsonArray("records") ?: return@use emptyList()
                val savedAt = Instant.now().toString()
                arr.mapNotNull { el ->
                    val o = el.asJsonObject
                    SavedCoveragePoint(
                        id = o.get("id")?.asString ?: return@mapNotNull null,
                        operatorName = o.get("operator")?.asString ?: operator,
                        latitude = o.get("latitude")?.asDouble ?: return@mapNotNull null,
                        longitude = o.get("longitude")?.asDouble ?: return@mapNotNull null,
                        coverageType = o.get("coverage_type")?.asString ?: "unknown",
                        source = o.get("source")?.asString ?: "unknown",
                        recordedAtIso = o.get("recorded_at")?.asString,
                        landmark = o.get("landmark")?.asString,
                        limitations = o.get("limitations")?.asString,
                        savedAtIso = savedAt
                    )
                }
            }
        }
    }
}
