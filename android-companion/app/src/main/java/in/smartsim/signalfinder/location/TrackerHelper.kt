package `in`.smartsim.signalfinder.location

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import androidx.core.content.ContextCompat

/**
 * Pure Android LocationManager + SensorManager compass tracker.
 * Works fully offline without Google Play Services or internet access.
 */
class TrackerHelper(
    private val context: Context,
    private val onLocation: (location: Location, totalDistanceMeters: Float) -> Unit,
    private val onHeading: (azimuthDegrees: Float?) -> Unit
) : LocationListener, SensorEventListener {

    private val locationManager = context.getSystemService(Context.LOCATION_SERVICE) as LocationManager
    private val sensorManager = context.getSystemService(Context.SENSOR_SERVICE) as SensorManager
    private val rotationSensor: Sensor? = sensorManager.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)

    private var previousLocation: Location? = null
    private var totalDistanceMeters: Float = 0f
    private val rotationMatrix = FloatArray(9)
    private val orientationAngles = FloatArray(3)

    fun hasFineLocation(): Boolean {
        return ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.ACCESS_FINE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED
    }

    fun start() {
        totalDistanceMeters = 0f
        previousLocation = null
        if (hasFineLocation()) {
            try {
                if (locationManager.isProviderEnabled(LocationManager.GPS_PROVIDER)) {
                    locationManager.requestLocationUpdates(
                        LocationManager.GPS_PROVIDER,
                        3000L,
                        3f,
                        this
                    )
                }
            } catch (_: SecurityException) {
            }
        }
        rotationSensor?.let {
            sensorManager.registerListener(this, it, SensorManager.SENSOR_DELAY_UI)
        } ?: onHeading(null)
    }

    fun stop() {
        try {
            locationManager.removeUpdates(this)
        } catch (_: Exception) {
        }
        sensorManager.unregisterListener(this)
    }

    override fun onLocationChanged(location: Location) {
        val prev = previousLocation
        if (prev != null && location.accuracy <= 60f) {
            val step = prev.distanceTo(location)
            if (step >= 2f && step < 250f) {
                totalDistanceMeters += step
            }
        }
        previousLocation = location
        onLocation(location, totalDistanceMeters)
    }

    override fun onSensorChanged(event: SensorEvent?) {
        if (event?.sensor?.type != Sensor.TYPE_ROTATION_VECTOR) return
        SensorManager.getRotationMatrixFromVector(rotationMatrix, event.values)
        SensorManager.getOrientation(rotationMatrix, orientationAngles)
        val deg = Math.toDegrees(orientationAngles[0].toDouble()).toFloat()
        val azimuth = (deg + 360f) % 360f
        onHeading(azimuth)
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {
        if (accuracy == SensorManager.SENSOR_STATUS_UNRELIABLE) {
            onHeading(null)
        }
    }
}
