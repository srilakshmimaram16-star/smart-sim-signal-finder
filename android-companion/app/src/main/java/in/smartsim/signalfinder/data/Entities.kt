package `in`.smartsim.signalfinder.data

import androidx.room.Entity
import androidx.room.PrimaryKey

/**
 * Local field measurement record.
 * NEVER stores phone numbers, IMSI, IMEI, ICCID, contacts, or messages.
 */
@Entity(tableName = "local_signal_records")
data class LocalSignalRecord(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val anonymousSessionId: String,
    val operatorName: String,
    val latitude: Double,
    val longitude: Double,
    val gpsAccuracyMeters: Float,
    val serviceState: String, // IN_SERVICE | OUT_OF_SERVICE | EMERGENCY_ONLY | UNKNOWN | UNAVAILABLE
    val signalDbm: Int?,
    val rsrpDbm: Int?,
    val rsrqDb: Int?,
    val networkType: String?,
    val isRoaming: Boolean?,
    val recordedAtIso: String,
    val consentToUpload: Boolean,
    val uploaded: Boolean = false
)

@Entity(tableName = "saved_coverage_points")
data class SavedCoveragePoint(
    @PrimaryKey val id: String,
    val operatorName: String,
    val latitude: Double,
    val longitude: Double,
    val coverageType: String,
    val source: String,
    val recordedAtIso: String?,
    val landmark: String?,
    val limitations: String?,
    val savedAtIso: String
)

@Entity(tableName = "saved_routes")
data class SavedRouteInfo(
    @PrimaryKey val targetId: String,
    val distanceMeters: Double,
    val durationSeconds: Double,
    val geometryJson: String,
    val savedAtIso: String
)
