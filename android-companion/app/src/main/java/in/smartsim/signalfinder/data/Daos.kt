package `in`.smartsim.signalfinder.data

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query

@Dao
interface SignalRecordDao {
    @Insert
    suspend fun insert(record: LocalSignalRecord): Long

    @Query("SELECT * FROM local_signal_records ORDER BY id DESC LIMIT 100")
    suspend fun getRecent(): List<LocalSignalRecord>

    @Query("SELECT * FROM local_signal_records WHERE consentToUpload = 1 AND uploaded = 0 ORDER BY id ASC LIMIT 200")
    suspend fun getPendingConsented(): List<LocalSignalRecord>

    @Query("UPDATE local_signal_records SET uploaded = 1 WHERE id IN (:ids)")
    suspend fun markUploaded(ids: List<Long>)

    @Query("DELETE FROM local_signal_records")
    suspend fun deleteAll()
}

@Dao
interface SavedCoverageDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertAll(points: List<SavedCoveragePoint>)

    @Query("SELECT * FROM saved_coverage_points WHERE operatorName = :operator")
    suspend fun getByOperator(operator: String): List<SavedCoveragePoint>

    @Query("DELETE FROM saved_coverage_points")
    suspend fun deleteAll()
}

@Dao
interface SavedRouteDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(route: SavedRouteInfo)

    @Query("SELECT * FROM saved_routes WHERE targetId = :targetId LIMIT 1")
    suspend fun getByTargetId(targetId: String): SavedRouteInfo?
}
