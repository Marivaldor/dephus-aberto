package app.dephus.dephus

import android.app.Application
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions

/**
 * Cada dono usa o próprio projeto do Firebase, então o instalador não traz nenhum. A identificação
 * do projeto, que não é segredo, fica guardada para o Android conseguir mostrar um aviso quando
 * acorda o aplicativo sem abrir a tela.
 */
class DephusApplication : Application() {
    private val saved get() = getSharedPreferences("avisos", Context.MODE_PRIVATE)

    override fun onCreate() {
        super.onCreate()
        createChannel()
        val key = saved.getString("apiKey", null) ?: return
        val app = saved.getString("appId", null) ?: return
        if (FirebaseApp.getApps(this).isNotEmpty()) return
        FirebaseApp.initializeApp(
            this,
            FirebaseOptions.Builder()
                .setApiKey(key)
                .setApplicationId(app)
                .setGcmSenderId(saved.getString("messagingSenderId", null))
                .setProjectId(saved.getString("projectId", null))
                .build(),
        )
    }

    /** Uma lista vazia apaga o que havia. */
    fun keep(options: Map<String, String>) {
        val editor = saved.edit().clear()
        options.forEach { (name, value) -> editor.putString(name, value) }
        editor.commit()
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val channel =
            NotificationChannel("avisos", "Avisos", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Diz que há algo novo, sem o assunto."
                lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            }
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
    }
}
