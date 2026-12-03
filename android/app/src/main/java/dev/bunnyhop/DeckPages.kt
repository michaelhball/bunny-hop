package dev.bunnyhop

import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

fun JSONObject.string(key: String): String = optString(key)
fun JSONArray.objects() = (0 until length()).mapNotNull { optJSONObject(it) }
fun pin(label: String, kind: String, route: String) = JSONObject()
    .put("label", label).put("kind", kind).put("route", route)

class DeckPages(private val prefs: SharedPreferences) {
    private val pages = runCatching { JSONArray(prefs.getString("deckPages", "[]")) }.getOrDefault(JSONArray())
    private val tmuxPins = runCatching { JSONArray(prefs.getString("tmuxPins", "[]")) }.getOrDefault(JSONArray())
    init {
        if (!prefs.contains("deckPages")) {
            val old = runCatching { JSONArray(prefs.getString("pins", "[]")) }.getOrDefault(JSONArray())
            add("Work", JSONArray(old.objects().map {
                pin(it.string("name") + " · " + it.string("location"), "iTerm tab", "/tab/" + it.string("id"))
            }))
            add("Personal")
        }
    }
    val count get() = pages.length()
    fun title(page: Int) = if (page == 0) "tmux" else pages.getJSONObject(page - 1).getString("title")
    fun pins(page: Int): JSONArray = if (page == 0) tmuxPins else pages.getJSONObject(page - 1).getJSONArray("pins")
    fun add(name: String, pins: JSONArray = JSONArray()) {
        pages.put(JSONObject().put("title", name).put("pins", pins)); save()
    }
    fun rename(page: Int, name: String) { pages.getJSONObject(page - 1).put("title", name); save() }
    fun delete(page: Int) { require(page in 1..count); pages.remove(page - 1); save() }
    fun addPin(page: Int, entry: JSONObject) {
        if (pins(page).objects().none { it.string("route") == entry.string("route") }) {
            pins(page).put(entry); save()
        }
    }
    fun save() { prefs.edit().putString("deckPages", pages.toString()).putString("tmuxPins", tmuxPins.toString()).apply() }
}
