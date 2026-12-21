package com.darshan.jarvis

import android.content.Context
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

class JarvisApi(context: Context) {
    private val store = JarvisStore(context)

    private fun request(path: String, method: String = "GET", body: String? = null): String {
        val baseUrl = store.serverUrl.trim().removeSuffix("/")
        require(baseUrl.startsWith("https://") || baseUrl.startsWith("http://127.0.0.1") ||
            baseUrl.startsWith("http://10.0.2.2")) {
            "Use HTTPS for remote JARVIS servers. HTTP is allowed only for local development."
        }
        val token = store.token.trim()
        require(token.isNotEmpty()) { "Save your JARVIS access token before connecting." }

        val connection = URL(baseUrl + path).openConnection() as HttpURLConnection
        try {
            connection.requestMethod = method
            connection.connectTimeout = 10000
            connection.readTimeout = 30000
            connection.setRequestProperty("Authorization", "Bearer $token")
            connection.setRequestProperty("Content-Type", "application/json")
            if (body != null) {
                connection.doOutput = true
                connection.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            }
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val text = stream?.bufferedReader()?.use { it.readText() } ?: ""
            if (code !in 200..299) error("HTTP $code: $text")
            return text
        } finally {
            connection.disconnect()
        }
    }

    fun health() = request("/health")
    fun chat(message: String): String {
        val body = JSONObject().put("message", message).toString()
        return request("/chat", "POST", body)
    }
    fun evaluateAlert(eventKey: String, level: String, message: String): String {
        val body = JSONObject()
            .put("event_key", eventKey)
            .put("level", level)
            .put("message", message)
            .toString()
        return request("/alerts/evaluate", "POST", body)
    }
}
