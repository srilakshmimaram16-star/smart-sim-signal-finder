package `in`.smartsim.signalfinder

import android.Manifest
import android.content.Intent
import android.location.Location
import android.os.Build
import android.os.Bundle
import android.widget.ArrayAdapter
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import `in`.smartsim.signalfinder.data.AppDatabase
import `in`.smartsim.signalfinder.data.LocalSignalRecord
import `in`.smartsim.signalfinder.databinding.ActivityMainBinding
import `in`.smartsim.signalfinder.location.TrackerHelper
import `in`.smartsim.signalfinder.network.BackendClient
import `in`.smartsim.signalfinder.service.SignalMonitorService
import `in`.smartsim.signalfinder.telephony.LiveSimSnapshot
import `in`.smartsim.signalfinder.telephony.SimMonitor
import `in`.smartsim.signalfinder.telephony.SimSubscriptionItem
import `in`.smartsim.signalfinder.voice.AlertManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.Instant
import java.util.UUID

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var simMonitor: SimMonitor
    private lateinit var tracker: TrackerHelper
    private lateinit var alerts: AlertManager
    private lateinit var db: AppDatabase
    private val backend = BackendClient()

    private var subscriptions: List<SimSubscriptionItem> = emptyList()
    private var selectedSub: SimSubscriptionItem? = null
    private var latestLocation: Location? = null
    private var latestSnapshot: LiveSimSnapshot? = null
    private var anonymousSessionId: String = UUID.randomUUID().toString()
    private var selectedLang = "en"
    private var isTracking = false

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { _ ->
        loadSubscriptions()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        db = AppDatabase.getInstance(this)
        alerts = AlertManager(this)
        simMonitor = SimMonitor(this) { snap -> runOnUiThread { onSimUpdate(snap) } }
        tracker = TrackerHelper(
            this,
            onLocation = { loc, totalM ->
                latestLocation = loc
                runOnUiThread {
                    binding.gpsText.text =
                        "GPS: ${"%.5f".format(loc.latitude)}, ${"%.5f".format(loc.longitude)} (±${loc.accuracy.toInt()} m)"
                    binding.distanceText.text = "Distance walked: ${totalM.toInt()} m"
                }
            },
            onHeading = { azimuth ->
                runOnUiThread {
                    binding.compassText.text = if (azimuth != null) {
                        "Compass heading: ${azimuth.toInt()}°"
                    } else {
                        "Compass heading: Unavailable"
                    }
                }
            }
        )

        setupLanguageSpinner()
        setupButtons()
        requestRequiredPermissions()
        refreshSavedCount()
    }

    private fun setupLanguageSpinner() {
        val items = listOf("English (en-IN)", "తెలుగు - Telugu (te-IN)", "हिन्दी - Hindi (hi-IN)")
        binding.langSpinner.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, items)
        binding.langSpinner.setOnItemSelectedListenerCompat { pos ->
            selectedLang = when (pos) {
                1 -> "te"
                2 -> "hi"
                else -> "en"
            }
            val ok = alerts.setLanguage(selectedLang)
            if (!ok) {
                Toast.makeText(this, "TTS voice for selected language may be missing on device.", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun setupButtons() {
        binding.startBtn.setOnClickListener { startTracking() }
        binding.stopBtn.setOnClickListener { stopTracking() }
        binding.testAlertBtn.setOnClickListener {
            alerts.announceSignalDetected(selectedSub?.carrierName ?: "Selected SIM", null, selectedLang)
        }
        binding.syncBtn.setOnClickListener { syncConsentedRecords() }
        binding.downloadAreaBtn.setOnClickListener { downloadCoverageOffline() }
        binding.deleteLocalBtn.setOnClickListener { deleteAllLocalRecords() }
    }

    private fun requestRequiredPermissions() {
        val perms = mutableListOf(
            Manifest.permission.READ_PHONE_STATE,
            Manifest.permission.ACCESS_FINE_LOCATION,
            Manifest.permission.ACCESS_COARSE_LOCATION
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            perms.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        permissionLauncher.launch(perms.toTypedArray())
    }

    private fun loadSubscriptions() {
        subscriptions = simMonitor.getActiveSubscriptions()
        if (subscriptions.isEmpty()) {
            binding.simStatusText.text = getString(R.string.sim_unavailable)
            binding.simSpinner.adapter = ArrayAdapter(
                this,
                android.R.layout.simple_spinner_dropdown_item,
                listOf("No active SIM / permission denied")
            )
            return
        }
        val labels = subscriptions.map { it.displayName }
        binding.simSpinner.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, labels)
        selectedSub = subscriptions.first()
        binding.simSpinner.setOnItemSelectedListenerCompat { pos ->
            if (pos in subscriptions.indices) selectedSub = subscriptions[pos]
        }
    }

    private fun startTracking() {
        val sub = selectedSub
        if (sub == null) {
            Toast.makeText(this, "Grant SIM permission and select an active SIM slot first.", Toast.LENGTH_LONG).show()
            return
        }
        anonymousSessionId = UUID.randomUUID().toString()
        isTracking = true
        binding.startBtn.isEnabled = false
        binding.stopBtn.isEnabled = true

        ContextCompat.startForegroundService(this, Intent(this, SignalMonitorService::class.java))
        simMonitor.startMonitoring(sub)
        tracker.start()
        Toast.makeText(this, "Tracking ${sub.displayName}. Watch traffic while walking!", Toast.LENGTH_SHORT).show()
    }

    private fun stopTracking() {
        isTracking = false
        simMonitor.stopMonitoring()
        tracker.stop()
        stopService(Intent(this, SignalMonitorService::class.java))
        binding.startBtn.isEnabled = true
        binding.stopBtn.isEnabled = false
    }

    private fun onSimUpdate(snap: LiveSimSnapshot) {
        latestSnapshot = snap
        val signalPart = when {
            snap.rsrpDbm != null -> "RSRP: ${snap.rsrpDbm} dBm"
            snap.signalDbm != null -> "Signal: ${snap.signalDbm} dBm"
            else -> "Signal: Unavailable"
        }
        binding.simStatusText.text = "${snap.operatorName}: ${snap.serviceState}\n$signalPart · ${snap.networkType ?: "UNKNOWN"}\n${snap.note}"

        if (snap.transitionedToVerifiedService) {
            alerts.announceSignalDetected(snap.operatorName, snap.networkType, selectedLang)
            Toast.makeText(this, "Signal detected: ${snap.operatorName}", Toast.LENGTH_LONG).show()
        }

        // Persist locally offline if we have GPS location
        val loc = latestLocation
        if (isTracking && loc != null) {
            val consented = binding.consentCheckbox.isChecked
            val record = LocalSignalRecord(
                anonymousSessionId = anonymousSessionId,
                operatorName = snap.operatorName,
                latitude = loc.latitude,
                longitude = loc.longitude,
                gpsAccuracyMeters = loc.accuracy,
                serviceState = snap.serviceState,
                signalDbm = snap.signalDbm,
                rsrpDbm = snap.rsrpDbm,
                rsrqDb = snap.rsrqDb,
                networkType = snap.networkType,
                isRoaming = snap.isRoaming,
                recordedAtIso = Instant.now().toString(),
                consentToUpload = consented
            )
            lifecycleScope.launch(Dispatchers.IO) {
                db.signalRecordDao().insert(record)
                withContext(Dispatchers.Main) { refreshSavedCount() }
            }
        }
    }

    private fun syncConsentedRecords() {
        if (!binding.consentCheckbox.isChecked) {
            Toast.makeText(this, "Enable the consent checkbox to upload anonymized records.", Toast.LENGTH_LONG).show()
            return
        }
        lifecycleScope.launch(Dispatchers.IO) {
            val pending = db.signalRecordDao().getPendingConsented()
            if (pending.isEmpty()) {
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@MainActivity, "No pending consented records to upload.", Toast.LENGTH_SHORT).show()
                }
                return@launch
            }
            val result = backend.uploadConsentedMeasurements(pending)
            result.onSuccess { accepted ->
                db.signalRecordDao().markUploaded(pending.map { it.id })
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@MainActivity, "Uploaded $accepted anonymized record(s) for moderation.", Toast.LENGTH_LONG).show()
                }
            }.onFailure { err ->
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@MainActivity, "Upload skipped: ${err.message}", Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun downloadCoverageOffline() {
        val loc = latestLocation
        val op = selectedSub?.carrierName ?: "Jio"
        if (loc == null) {
            Toast.makeText(this, "Start tracking briefly to acquire GPS before downloading area data.", Toast.LENGTH_LONG).show()
            return
        }
        lifecycleScope.launch(Dispatchers.IO) {
            val res = backend.fetchSavedCoverage(op, loc.latitude, loc.longitude, 5000)
            res.onSuccess { pts ->
                db.savedCoverageDao().upsertAll(pts)
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@MainActivity, "Saved ${pts.size} coverage point(s) offline.", Toast.LENGTH_LONG).show()
                }
            }.onFailure { err ->
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@MainActivity, "Download failed: ${err.message}", Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun deleteAllLocalRecords() {
        lifecycleScope.launch(Dispatchers.IO) {
            db.signalRecordDao().deleteAll()
            db.savedCoverageDao().deleteAll()
            withContext(Dispatchers.Main) {
                refreshSavedCount()
                Toast.makeText(this@MainActivity, "All local signal records deleted.", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun refreshSavedCount() {
        lifecycleScope.launch(Dispatchers.IO) {
            val count = db.signalRecordDao().getRecent().size
            withContext(Dispatchers.Main) {
                binding.localCountText.text = "Local records stored: $count"
            }
        }
    }

    override fun onDestroy() {
        stopTracking()
        alerts.shutdown()
        super.onDestroy()
    }
}

private fun android.widget.Spinner.setOnItemSelectedListenerCompat(onSelected: (Int) -> Unit) {
    onItemSelectedListener = object : android.widget.AdapterView.OnItemSelectedListener {
        override fun onItemSelected(parent: android.widget.AdapterView<*>?, view: android.view.View?, pos: Int, id: Long) {
            onSelected(pos)
        }
        override fun onNothingSelected(parent: android.widget.AdapterView<*>?) {}
    }
}
