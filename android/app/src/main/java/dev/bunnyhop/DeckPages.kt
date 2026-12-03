package dev.bunnyhop

import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

fun JSONObject.string(key: String): String = optString(key)
fun JSONArray.objects() = (0 until length()).mapNotNull { optJSONObject(it) }
fun pin(label: String, kind: String, route: String) = JSONObject()
    .put("label", label).put("kind", kind).put("route", route)

class DeckPages(private val prefs: SharedPreferences) {
    private fun savedList(key: String) = JSONArray(prefs.getString(key, "[]"))
    private val pages: JSONArray

    init {
        if (prefs.getInt("layoutVersion", 0) >= 2) {
            pages = savedList("deckPages")
        } else {
            pages = JSONArray()
            // The first page in the old layout was implicit, so preserve it at
            // index zero. Existing selected-page indices continue to match.
            if (prefs.contains("deckPages") || prefs.contains("tmuxPins") || prefs.contains("pins")) {
                pages.put(page("tmux", true, savedList("tmuxPins")))
                if (prefs.contains("deckPages")) {
                    for (entry in savedList("deckPages").objects()) pages.put(entry)
                } else {
                    val oldPins = savedList("pins").objects().map {
                        pin(it.string("name") + " · " + it.string("location"), "iTerm tab", "/tab/" + it.string("id"))
                    }
                    pages.put(page("Work", false, JSONArray(oldPins)))
                    pages.put(page("Personal", false))
                }
            }
            save()
        }
    }

    private fun page(title: String, live: Boolean, pins: JSONArray = JSONArray()) =
        JSONObject().put("title", title).put("liveTmux", live).put("pins", pins)

    val count get() = pages.length()
    fun title(index: Int): String = pages.getJSONObject(index).getString("title")
    fun pins(index: Int): JSONArray = pages.getJSONObject(index).getJSONArray("pins")
    fun live(index: Int): Boolean = pages.optJSONObject(index)?.optBoolean("liveTmux") == true
    fun add(name: String, live: Boolean) { pages.put(page(name, live)); save() }
    fun setLive(index: Int, live: Boolean) { pages.getJSONObject(index).put("liveTmux", live); save() }
    fun rename(index: Int, name: String) { pages.getJSONObject(index).put("title", name); save() }
    fun delete(index: Int) { require(index in 0 until count); pages.remove(index); save() }
    fun addPin(page: Int, entry: JSONObject) {
        if (pins(page).objects().none { it.string("route") == entry.string("route") }) {
            pins(page).put(entry); save()
        }
    }
    fun updateWindowNames(windows: List<JSONObject>): Boolean {
        val names = windows.filter { it.has("pinRoute") }.associate { it.string("pinRoute") to it.string("name") }
        var changed = false
        for (page in 0 until count) for (entry in pins(page).objects()) {
            val name = names[entry.string("route")] ?: continue
            if (name != entry.string("label")) { entry.put("label", name); changed = true }
        }
        if (changed) save()
        return changed
    }
    fun save() {
        prefs.edit().putInt("layoutVersion", 2).putString("deckPages", pages.toString())
            .remove("pins").remove("tmuxPins").apply()
    }
}
