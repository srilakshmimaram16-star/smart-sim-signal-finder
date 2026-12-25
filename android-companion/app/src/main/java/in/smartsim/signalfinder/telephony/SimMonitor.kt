package `in`.smartsim.signalfinder.telephony

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.telephony.CellSignalStrengthLte
import android.telephony.CellSignalStrengthNr
import android.telephony.PhoneStateListener
import android.telephony.ServiceState
import android.telephony.SignalStrength
import android.telephony.SubscriptionInfo
import android.telephony.SubscriptionManager
import android.telephony.TelephonyCallback
import android.telephony.TelephonyManager
import androidx.annotation.RequiresApi
import androidx.core.content.ContextCompat

data class SimSubscriptionItem(
    val subscriptionId: Int,
    val slotIndex: Int,
    val displayName: String,
    val carrierName: String
)

data class LiveSimSnapshot(
    val subscriptionId: Int,
    val operatorName: String,
    val serviceState: String, // IN_SERVICE | OUT_OF_SERVICE | EMERGENCY_ONLY | UNKNOWN | UNAVAILABLE
    val isRoaming: Boolean?,
    val signalDbm: Int?,
    val rsrpDbm: Int?,
    val rsrqDb: Int?,
    val networkType: String?,
    val transitionedToVerifiedService: Boolean,
    val note: String
)

/**
 * Monitors a SPECIFIC selected SIM subscription via SubscriptionManager and
 * TelephonyManager.createForSubscriptionId().
 *
 * Rules enforced:
 * - Never treats Wi-Fi or mobile internet connectivity as voice/cellular service.
 * - Requires a short stability check (consecutive IN_SERVICE confirmations) before
 *   triggering transitionToVerifiedService=true so fluctuating bars don't spam alerts.
 * - Clearly returns UNAVAILABLE if permissions are missing or the device refuses readings.
 */
class SimMonitor(
    private val context: Context,
    private val onUpdate: (LiveSimSnapshot) -> Unit
) {
    private var activeTelephonyManager: TelephonyManager? = null
    private var modernCallback: TelephonyCallback? = null
    @Suppress("DEPRECATION")
    private var legacyListener: PhoneStateListener? = null

    private var selectedSubId: Int = SubscriptionManager.INVALID_SUBSCRIPTION_ID
    private var selectedOperatorLabel: String = "Unknown"

    private var lastRawState: String = "UNKNOWN"
    private var lastConfirmedState: String = "UNKNOWN"
    private var consecutiveInServiceCount: Int = 0
    private val stabilityRequiredCount: Int = 2

    private var latestDbm: Int? = null
    private var latestRsrp: Int? = null
    private var latestRsrq: Int? = null
    private var latestRoaming: Boolean? = null
    private var latestNetType: String? = null

    fun hasPhonePermission(): Boolean {
        return ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_PHONE_STATE
        ) == PackageManager.PERMISSION_GRANTED
    }

    fun hasLocationPermission(): Boolean {
        return ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.ACCESS_FINE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED ||
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.ACCESS_COARSE_LOCATION
            ) == PackageManager.PERMISSION_GRANTED
    }

    fun getActiveSubscriptions(): List<SimSubscriptionItem> {
        if (!hasPhonePermission()) return emptyList()
        val subMgr = context.getSystemService(SubscriptionManager::class.java) ?: return emptyList()
        return try {
            val list: List<SubscriptionInfo>? = subMgr.activeSubscriptionInfoList
            list?.map { info ->
                val rawCarrier = (info.carrierName ?: info.displayName ?: "SIM ${info.simSlotIndex + 1}").toString()
                SimSubscriptionItem(
                    subscriptionId = info.subscriptionId,
                    slotIndex = info.simSlotIndex,
                    displayName = "SIM ${info.simSlotIndex + 1}: $rawCarrier",
                    carrierName = normalizeIndianOperator(rawCarrier)
                )
            } ?: emptyList()
        } catch (_: SecurityException) {
            emptyList()
        }
    }

    fun startMonitoring(subItem: SimSubscriptionItem) {
        stopMonitoring()
        if (!hasPhonePermission()) {
            onUpdate(
                LiveSimSnapshot(
                    subItem.subscriptionId,
                    subItem.carrierName,
                    "UNAVAILABLE",
                    null, null, null, null, null,
                    false,
                    "Live SIM status unavailable: READ_PHONE_STATE permission not granted."
                )
            )
            return
        }

        val baseTm = context.getSystemService(TelephonyManager::class.java) ?: run {
            onUpdate(
                LiveSimSnapshot(
                    subItem.subscriptionId,
                    subItem.carrierName,
                    "UNAVAILABLE",
                    null, null, null, null, null,
                    false,
                    "Telephony service unavailable on this device."
                )
            )
            return
        }

        selectedSubId = subItem.subscriptionId
        selectedOperatorLabel = subItem.carrierName
        lastRawState = "UNKNOWN"
        lastConfirmedState = "UNKNOWN"
        consecutiveInServiceCount = 0

        val scopedTm = baseTm.createForSubscriptionId(subItem.subscriptionId)
        activeTelephonyManager = scopedTm

        try {
            latestNetType = readNetworkType(scopedTm)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                registerModernCallback(scopedTm)
            } else {
                registerLegacyListener(scopedTm)
            }
        } catch (se: SecurityException) {
            onUpdate(
                LiveSimSnapshot(
                    selectedSubId,
                    selectedOperatorLabel,
                    "UNAVAILABLE",
                    null, null, null, null, null,
                    false,
                    "Android denied telephony callback (${se.message})."
                )
            )
        }
    }

    fun stopMonitoring() {
        val tm = activeTelephonyManager ?: return
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                modernCallback?.let { tm.unregisterTelephonyCallback(it) }
                modernCallback = null
            } else {
                @Suppress("DEPRECATION")
                legacyListener?.let { tm.listen(it, PhoneStateListener.LISTEN_NONE) }
                legacyListener = null
            }
        } catch (_: Exception) {
        }
        activeTelephonyManager = null
    }

    @RequiresApi(Build.VERSION_CODES.S)
    private fun registerModernCallback(tm: TelephonyManager) {
        val cb = object : TelephonyCallback(),
            TelephonyCallback.ServiceStateListener,
            TelephonyCallback.SignalStrengthsListener {

            override fun onServiceStateChanged(serviceState: ServiceState) {
                handleServiceState(serviceState)
            }

            override fun onSignalStrengthsChanged(signalStrength: SignalStrength) {
                handleSignalStrength(signalStrength)
            }
        }
        modernCallback = cb
        tm.registerTelephonyCallback(context.mainExecutor, cb)
    }

    @Suppress("DEPRECATION")
    private fun registerLegacyListener(tm: TelephonyManager) {
        val listener = object : PhoneStateListener() {
            override fun onServiceStateChanged(serviceState: ServiceState?) {
                if (serviceState != null) handleServiceState(serviceState)
            }

            override fun onSignalStrengthsChanged(signalStrength: SignalStrength?) {
                if (signalStrength != null) handleSignalStrength(signalStrength)
            }
        }
        legacyListener = listener
        tm.listen(
            listener,
            PhoneStateListener.LISTEN_SERVICE_STATE or PhoneStateListener.LISTEN_SIGNAL_STRENGTHS
        )
    }

    private fun handleServiceState(ss: ServiceState) {
        val stateName = when (ss.state) {
            ServiceState.STATE_IN_SERVICE -> "IN_SERVICE"
            ServiceState.STATE_OUT_OF_SERVICE -> "OUT_OF_SERVICE"
            ServiceState.STATE_EMERGENCY_ONLY -> "EMERGENCY_ONLY"
            ServiceState.STATE_POWER_OFF -> "OUT_OF_SERVICE"
            else -> "UNKNOWN"
        }
        latestRoaming = ss.roaming
        lastRawState = stateName
        val opAlpha = if (hasLocationPermission()) ss.operatorAlphaLong else null
        val displayOp = if (!opAlpha.isNullOrBlank()) normalizeIndianOperator(opAlpha) else selectedOperatorLabel

        var transitioned = false
        if (stateName == "IN_SERVICE") {
            consecutiveInServiceCount += 1
            val wasNoService = lastConfirmedState == "OUT_OF_SERVICE" || lastConfirmedState == "EMERGENCY_ONLY"
            if (wasNoService && consecutiveInServiceCount >= stabilityRequiredCount) {
                transitioned = true
                lastConfirmedState = "IN_SERVICE"
            } else if (lastConfirmedState == "UNKNOWN" && consecutiveInServiceCount >= stabilityRequiredCount) {
                lastConfirmedState = "IN_SERVICE"
            }
        } else {
            consecutiveInServiceCount = 0
            lastConfirmedState = stateName
        }

        val note = when {
            !hasLocationPermission() ->
                "Location permission missing: Android 14/15 may hide operator details from ServiceState."
            stateName == "EMERGENCY_ONLY" ->
                "Emergency calls only — selected operator service is not registered."
            stateName == "OUT_OF_SERVICE" ->
                "No cellular service on this SIM."
            stateName == "IN_SERVICE" && !transitioned && lastConfirmedState != "IN_SERVICE" ->
                "Checking stability ($consecutiveInServiceCount/$stabilityRequiredCount)..."
            else ->
                "Reported directly by Android TelephonyManager for selected subscription."
        }

        onUpdate(
            LiveSimSnapshot(
                subscriptionId = selectedSubId,
                operatorName = displayOp,
                serviceState = stateName,
                isRoaming = latestRoaming,
                signalDbm = latestDbm,
                rsrpDbm = latestRsrp,
                rsrqDb = latestRsrq,
                networkType = latestNetType,
                transitionedToVerifiedService = transitioned,
                note = note
            )
        )
    }

    private fun handleSignalStrength(strength: SignalStrength) {
        latestDbm = null
        latestRsrp = null
        latestRsrq = null

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            for (cell in strength.cellSignalStrengths) {
                when (cell) {
                    is CellSignalStrengthNr -> {
                        if (cell.ssRsrp != Int.MAX_VALUE) latestRsrp = cell.ssRsrp
                        if (cell.ssRsrq != Int.MAX_VALUE) latestRsrq = cell.ssRsrq
                        if (cell.dbm != Int.MAX_VALUE) latestDbm = cell.dbm
                    }
                    is CellSignalStrengthLte -> {
                        if (latestRsrp == null && cell.rsrp != Int.MAX_VALUE) latestRsrp = cell.rsrp
                        if (latestRsrq == null && cell.rsrq != Int.MAX_VALUE) latestRsrq = cell.rsrq
                        if (latestDbm == null && cell.dbm != Int.MAX_VALUE) latestDbm = cell.dbm
                    }
                    else -> {
                        if (latestDbm == null && cell.dbm != Int.MAX_VALUE) latestDbm = cell.dbm
                    }
                }
            }
        }

        // IMPORTANT: Signal strength readings ALONE must NEVER trigger "Signal detected"!
        onUpdate(
            LiveSimSnapshot(
                subscriptionId = selectedSubId,
                operatorName = selectedOperatorLabel,
                serviceState = lastRawState,
                isRoaming = latestRoaming,
                signalDbm = latestDbm,
                rsrpDbm = latestRsrp,
                rsrqDb = latestRsrq,
                networkType = latestNetType,
                transitionedToVerifiedService = false,
                note = "Signal measurement updated. Voice/service status relies strictly on ServiceState."
            )
        )
    }

    private fun readNetworkType(tm: TelephonyManager): String? {
        return try {
            if (!hasPhonePermission()) return null
            when (tm.dataNetworkType) {
                TelephonyManager.NETWORK_TYPE_NR -> "5G_NR"
                TelephonyManager.NETWORK_TYPE_LTE -> "4G_LTE"
                TelephonyManager.NETWORK_TYPE_HSPAP,
                TelephonyManager.NETWORK_TYPE_UMTS,
                TelephonyManager.NETWORK_TYPE_HSDPA -> "3G"
                TelephonyManager.NETWORK_TYPE_EDGE,
                TelephonyManager.NETWORK_TYPE_GPRS -> "2G"
                else -> "UNKNOWN"
            }
        } catch (_: SecurityException) {
            null
        }
    }

    companion object {
        fun normalizeIndianOperator(raw: String): String {
            val low = raw.lowercase()
            return when {
                low.contains("jio") -> "Jio"
                low.contains("airtel") -> "Airtel"
                low.contains("vi") || low.contains("vodafone") || low.contains("idea") -> "Vi"
                low.contains("bsnl") -> "BSNL"
                else -> raw.ifBlank { "Unknown" }
            }
        }
    }
}
