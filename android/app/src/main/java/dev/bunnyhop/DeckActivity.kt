package dev.bunnyhop

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowInsets
import android.widget.*
import com.journeyapps.barcodescanner.CaptureActivity
import org.json.JSONArray
import org.json.JSONObject
import java.util.ArrayDeque
import java.util.concurrent.Executors
import kotlin.math.abs
import kotlin.math.roundToInt

class DeckActivity : Activity() {
    private val paper = Color.rgb(25, 22, 30)
    private val card = Color.rgb(54, 46, 60)
    private val pink = Color.rgb(255, 195, 220)
    private val muted = Color.rgb(207, 193, 208)
    private val prefs by lazy { getPreferences(MODE_PRIVATE) }
    private val deck by lazy { DeckPages(prefs) }
    private var mac: MacConnection? = null
    private var source = ""
    private var page = 0
    private var visible = false
    private var connected = false
    private var reading = false
    private var sending = false
    private var generation = 0
    private var revision = 0L
    private var previous = ""
    private val pending = ArrayDeque<String>()
    private val reader = Executors.newSingleThreadExecutor()
    private val commands = Executors.newSingleThreadExecutor()
    private val config = Executors.newSingleThreadExecutor()
    private val ui = Handler(Looper.getMainLooper())
    private val refresh = Runnable { refreshState() }
    private lateinit var setup: Button
    private lateinit var status: TextView
    private lateinit var nav: LinearLayout
    private lateinit var navScroll: HorizontalScrollView
    private lateinit var surface: PageSurface
    private lateinit var windows: LinearLayout
    private lateinit var pins: LinearLayout
    private lateinit var dictate: Button
    private fun dp(value: Int) = (value * resources.displayMetrics.density).roundToInt()
    private fun column() = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
    private fun label(value: String, size: Int, color: Int = Color.WHITE) = TextView(this).apply {
        text = value; textSize = size.toFloat(); setTextColor(color)
    }
    private fun background(color: Int, radius: Int = 12) = GradientDrawable().apply {
        setColor(color); cornerRadius = dp(radius).toFloat()
    }
    private fun button(value: String, color: Int = card, click: () -> Unit) = Button(this).apply {
        text = value; isAllCaps = false; setTextColor(if (color == pink) paper else Color.WHITE)
        minWidth = 0; minimumWidth = 0
        setPadding(dp(13), dp(6), dp(13), dp(6))
        background = RippleDrawable(ColorStateList.valueOf(0x33ffffff), background(color), null)
        setOnClickListener { click() }
    }
    private fun params(w: Int = -1, h: Int = -2) = LinearLayout.LayoutParams(w, h)

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        mac = MacConnection.restore(prefs)
        source = prefs.getString("tmuxSource", "").orEmpty()
        val root = column().apply {
            setBackgroundColor(paper); setPadding(dp(18), dp(12), dp(18), dp(12))
        }
        if (android.os.Build.VERSION.SDK_INT >= 35) {
            root.setOnApplyWindowInsetsListener { view, insets ->
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
                view.setPadding(dp(18) + bars.left, dp(12) + bars.top, dp(18) + bars.right, dp(12) + bars.bottom)
                insets
            }
        }
        setContentView(root)
        val header = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
        val title = label(getString(R.string.app_name), 32).apply { setTypeface(typeface, Typeface.BOLD) }
        header.addView(title, LinearLayout.LayoutParams(0, -2, 1f))
        setup = button(if (mac == null) "Pair Mac" else "Setup") { if (mac == null) pairingMenu() else openSetup() }
        header.addView(setup); root.addView(header)
        status = label(if (mac == null) "Pair with your Mac" else "Connecting to Mac…", 14, muted)
        root.addView(status, params().apply { setMargins(0, dp(8), 0, dp(12)) })
        navScroll = HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false }
        nav = LinearLayout(this); navScroll.addView(nav); root.addView(navScroll)
        surface = PageSurface(); root.addView(surface, LinearLayout.LayoutParams(-1, 0, 1f).apply {
            topMargin = dp(12); bottomMargin = dp(8)
        })
        windows = addPage(); pins = addPage()
        dictate = button("Dictate", pink) { action("/mic") }
        dictate.contentDescription = "Dictate · toggle the Mac microphone"
        root.addView(dictate, params(-1, dp(60)))
        showPage((state?.getInt("page") ?: 0).coerceIn(0, deck.count))
        controls(false)
        if (state == null && intent.action == Intent.ACTION_VIEW) confirmPair(intent.dataString.orEmpty())
    }

    private fun addPage(): LinearLayout {
        val content = column()
        val scroll = ScrollView(this).apply { addView(content); isFillViewport = true }
        surface.addView(scroll)
        return content
    }
    private fun showPage(index: Int) {
        page = index.coerceIn(0, deck.count)
        surface.displayedChild = if (page == 0) 0 else 1
        nav.removeAllViews()
        for (i in 0..deck.count) {
            val text = if (i == 0) "tmux" else deck.title(i)
            val tab = button(text, if (i == page) pink else card) { showPage(i) }
            tab.isSelected = i == page
            nav.addView(tab, params(-2, dp(46)).apply { rightMargin = dp(6) })
            if (i == page) navScroll.post { navScroll.smoothScrollTo(tab.left - dp(6), 0) }
        }
        if (page != 0) renderPins()
    }
    private inner class PageSurface : ViewFlipper(this@DeckActivity) {
        private var startX = 0f
        private var startY = 0f
        override fun onInterceptTouchEvent(e: MotionEvent): Boolean {
            if (e.actionMasked == MotionEvent.ACTION_DOWN) { startX = e.x; startY = e.y }
            val dx = abs(e.x - startX)
            return e.actionMasked == MotionEvent.ACTION_MOVE && dx > dp(28) && dx > 1.5 * abs(e.y - startY)
        }
        override fun onTouchEvent(e: MotionEvent): Boolean {
            if (e.actionMasked == MotionEvent.ACTION_UP) {
                val dx = e.x - startX
                if (abs(dx) > dp(44)) showPage(page + if (dx < 0) 1 else -1) else performClick()
            }
            return true
        }
        override fun performClick(): Boolean { super.performClick(); return true }
    }
    private fun renderPins() {
        pins.removeAllViews()
        val entries = deck.pins(page).objects()
        if (entries.isEmpty()) {
            pins.addView(button("Add a button") { addMenu() }, params(-1, dp(70)))
            return
        }
        for (pair in entries.withIndex().chunked(2)) {
            val row = LinearLayout(this)
            for ((i, entry) in pair) {
                val key = column().apply {
                    background = RippleDrawable(ColorStateList.valueOf(0x33ffffff), background(card), null)
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(dp(14), dp(12), dp(14), dp(12))
                    isFocusable = true
                    contentDescription = entry.string("label") + ", " + entry.string("kind")
                    setOnClickListener { action(entry.string("route")) }
                    setOnLongClickListener { editPin(i); true }
                }
                key.addView(label(entry.string("kind"), 12, pink))
                key.addView(label(entry.string("label"), 19).apply {
                    setTypeface(typeface, Typeface.BOLD); maxLines = 2
                    ellipsize = android.text.TextUtils.TruncateAt.END
                }, params().apply { topMargin = dp(4) })
                key.isEnabled = connected
                row.addView(key, LinearLayout.LayoutParams(0, dp(99), 1f).apply { setMargins(dp(3), 0, dp(3), 0) })
            }
            if (pair.size == 1) row.addView(View(this), LinearLayout.LayoutParams(0, 0, 1f).apply {
                setMargins(dp(3), 0, dp(3), 0)
            })
            pins.addView(row, params().apply { bottomMargin = dp(7) })
        }
    }

    private fun menu(title: String, choices: List<String>, choose: (Int) -> Unit) {
        AlertDialog.Builder(this).setTitle(title).setItems(choices.toTypedArray()) { _, i -> choose(i) }
            .setNegativeButton("Cancel", null).show()
    }
    private fun message(title: String, value: String) {
        AlertDialog.Builder(this).setTitle(title).setMessage(value).setPositiveButton("OK", null).show()
    }
    private fun input(title: String, value: String = "", accept: (String) -> Unit) {
        val field = EditText(this).apply { setSingleLine(); setText(value); selectAll() }
        AlertDialog.Builder(this).setTitle(title).setView(field).setPositiveButton("Save") { _, _ ->
            field.text.toString().trim().takeIf { it.isNotEmpty() }?.let(accept)
        }.setNegativeButton("Cancel", null).show()
    }
    private fun openSetup() {
        val choices = mutableListOf("Add a button", "Choose tmux tab", "New page", "Pair Mac", "Connection details")
        if (page > 0) { choices.add("Rename page"); if (deck.count > 1) choices.add("Delete page") }
        menu("Setup", choices) { index -> when (choices[index]) {
            "Add a button" -> addMenu()
            "Choose tmux tab" -> load("/tabs") { result ->
                val tabs = result.getJSONArray("tabs").objects().filter { it.optBoolean("tmux") }
                menu("Tab running tmux", listOf("Automatic (single tmux client)") + tabs.map(::tabLabel)) { i ->
                    source = if (i == 0) "" else tabs[i - 1].string("id")
                    prefs.edit().putString("tmuxSource", source).apply()
                    generation++; pending.clear(); controls(false); showPage(0); refreshState()
                }
            }
            "New page" -> input("Name this page") { deck.add(it); showPage(deck.count) }
            "Connection details" -> mac?.let {
                message("Connection details", "${it.transport}\n${it.cipherSuite ?: "Waiting for a secure connection"}")
            }
            "Rename page" -> input("Rename page", deck.title(page)) { deck.rename(page, it); showPage(page) }
            "Delete page" -> AlertDialog.Builder(this).setTitle("Delete " + deck.title(page) + "?")
                .setMessage("This removes the page and its buttons.").setNegativeButton("Cancel", null)
                .setPositiveButton("Delete") { _, _ -> deck.delete(page); showPage(page - 1) }.show()
            else -> pairingMenu()
        } }
    }
    private fun addMenu() {
        if (mac == null) { pairingMenu(); return }
        if (page == 0) { menu("Add to page", (1..deck.count).map(deck::title)) { showPage(it + 1); addMenu() }; return }
        val target = page
        menu("Add to " + deck.title(target), listOf("Mac app or window", "iTerm tab", "Codex chat", "Chat link from Mac clipboard")) { i ->
            when (i) {
                0 -> chooseApp(target)
                1 -> load("/tabs") { data ->
                    val tabs = data.getJSONArray("tabs").objects()
                    menu("Choose iTerm tab", tabs.map(::tabLabel)) { k ->
                        add(target, tabs[k].string("name"), "iTerm tab", "/tab/" + tabs[k].string("id"))
                    }
                }
                2 -> load("/chats/codex") { data ->
                    val chats = data.getJSONArray("items").objects()
                    if (chats.isEmpty()) message("No indexed chats", "Copy a chat link on the Mac and use Chat link from Mac clipboard.")
                    else menu("Recent Codex chats", chats.map { it.string("name") }) { k ->
                        add(target, chats[k].string("name"), "Codex chat", "/chat/codex/" + chats[k].string("id"))
                    }
                }
                else -> load("/chats/clipboard") { data ->
                    val kind = if (data.string("app") == "claude") "Claude chat" else "Codex chat"
                    input("Name this button", kind) { add(target, it, kind, "/chat/" + data.string("app") + "/" + data.string("id")) }
                }
            }
        }
    }
    private fun chooseApp(target: Int) = load("/apps") { data ->
        val suggested = listOf("com.tinyspeck.slackmacgap", "com.openai.codex", "com.anthropic.claudefordesktop",
            "com.brave.Browser", "com.google.Chrome")
        val apps = data.getJSONArray("items").objects().sortedWith(compareBy<JSONObject>(
            { suggested.indexOf(it.string("id")).let { i -> if (i < 0) Int.MAX_VALUE else i } }, { it.string("name").lowercase() }))
        menu("Mac apps", apps.map { it.string("name") + if (!it.optBoolean("running", true)) " · installed" else "" }) { k ->
            val app = apps[k]; val name = app.string("name"); val route = "/apps/" + app.string("id")
            menu(name, if (app.optBoolean("running", true)) listOf("Pin whole app", "Choose a window…") else listOf("Pin whole app")) { i ->
                if (i == 0) add(target, name, "Mac app", route)
                else load(route) { result ->
                    val wins = result.getJSONArray("items").objects()
                    if (wins.isEmpty()) message(name, "No open windows available.")
                    else menu("Windows in $name", wins.mapIndexed { n, w -> "${n + 1}. ${w.string("name")}" }) { n ->
                        val w = wins[n]
                        input("Name this window", w.string("name")) { add(target, it, "$name window", "$route/" + w.string("id")) }
                    }
                }
            }
        }
    }
    private fun tabLabel(tab: JSONObject) = tab.string("name") + " · " + tab.string("location")
    private fun add(target: Int, name: String, kind: String, route: String) {
        deck.addPin(target, pin(name, kind, route)); showPage(target)
    }
    private fun editPin(index: Int) {
        val entries = deck.pins(page)
        val entry = entries.getJSONObject(index)
        menu(entry.string("label"), listOf("Rename", "Remove button")) { i ->
            if (i == 0) input("Button name", entry.string("label")) {
                entry.put("label", it); deck.save(); renderPins()
            } else { entries.remove(index); deck.save(); renderPins() }
        }
    }
    private fun load(path: String, ready: (JSONObject) -> Unit) {
        val connection = mac ?: return
        val session = generation
        val progress = AlertDialog.Builder(this).setMessage("Loading from Mac…").setNegativeButton("Cancel", null).show()
        config.execute {
            val result = runCatching { connection.request(path) }
            ui.post {
                if (isDestroyed || !progress.isShowing) return@post
                progress.dismiss()
                if (visible && session == generation) result.fold(ready) { message("Couldn’t load from Mac", errorText(it)) }
            }
        }
    }

    private fun pairingMenu() {
        menu("Pair Mac", listOf("Scan Mac QR code", "Paste pairing link")) { i ->
            when (i) {
                0 -> startActivityForResult(Intent(this, CaptureActivity::class.java).apply {
                    action = "com.google.zxing.client.android.SCAN"
                    putExtra("SCAN_FORMATS", "QR_CODE")
                    putExtra("PROMPT_MESSAGE", "Scan the QR code in the bunny hop Mac menu")
                }, 7)
                else -> input("Paste Mac pairing link") { confirmPair(it) }
            }
        }
    }
    @Deprecated("Platform activity result callback")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == 7 && resultCode == RESULT_OK) data?.getStringExtra("SCAN_RESULT")?.let(::confirmPair)
    }
    private fun confirmPair(link: String) {
        val pairing = runCatching { Pairing.parse(link) }.getOrNull()
        if (pairing == null) { message("Invalid pairing code", "Use the QR code from the bunny hop menu on your Mac."); return }
        val dialog = AlertDialog.Builder(this).setTitle("Pair with Mac?")
            .setNeutralButton("USB") { _, _ -> pair(pairing.overUsb()) }
            .setNegativeButton("Cancel", null)
        val usbHelp = "USB uses a cable with port forwarding set up on the Mac."
        if (pairing.host == "127.0.0.1") {
            dialog.setMessage(usbHelp)
        } else {
            dialog.setMessage("Wi-Fi connects to ${pairing.host}. $usbHelp")
            dialog.setPositiveButton("Wi-Fi") { _, _ -> pair(pairing) }
        }
        dialog.show()
    }
    private fun pair(pairing: Pairing) {
        config.execute {
            val result = runCatching { MacConnection.pair(pairing, prefs) }
            ui.post { if (!isDestroyed) result.fold(::useConnection) { message("Pairing failed", errorText(it)) } }
        }
    }
    private fun useConnection(connection: MacConnection?) {
        generation++; pending.clear(); controls(false); mac = connection
        setup.text = if (mac == null) "Pair Mac" else "Setup"
        status.text = "Connecting to Mac…"; refreshState()
    }

    private fun action(route: String) {
        if (!visible || !connected) return
        pending.addLast(route); revision++; ui.removeCallbacks(refresh); sendNext()
    }
    private fun sendNext() {
        val connection = mac ?: return
        if (sending || pending.isEmpty()) return
        sending = true
        val route = pending.removeFirst(); val session = generation; val selected = source
        commands.execute {
            val result = runCatching { connection.request(route, true, selected) }
            ui.post {
                sending = false
                if (visible && generation == session) result.exceptionOrNull()?.let {
                    pending.clear(); status.text = errorText(it)
                    Toast.makeText(this, errorText(it), Toast.LENGTH_LONG).show()
                }
                if (pending.isNotEmpty()) sendNext() else schedule(0)
            }
        }
    }
    private fun schedule(delay: Long) {
        ui.removeCallbacks(refresh)
        if (visible && mac != null) ui.postDelayed(refresh, delay)
    }
    private fun refreshState() {
        val connection = mac ?: return
        if (!visible || reading || sending) return
        reading = true
        val session = generation; val version = revision; val selected = source
        reader.execute {
            val result = runCatching { connection.request("/state", source = selected) }
            ui.post {
                reading = false
                if (!visible || sending) return@post
                if (session != generation || version != revision) { schedule(0); return@post }
                result.fold(::render) { status.text = errorText(it); controls(false) }
                schedule(1500)
            }
        }
    }
    private fun errorText(error: Throwable) = when (error) {
        is MacError -> error.message ?: "Mac request failed"
        is javax.net.ssl.SSLException -> "Mac identity could not be verified. Scan the Mac’s QR code again."
        is java.io.IOException -> "Mac offline · check the connection and the Mac companion."
        else -> error.message ?: "Mac request failed"
    }
    private fun render(data: JSONObject) {
        val notice = data.string("notice")
        status.text = if (notice.isEmpty()) "Connected to Mac" else "Mac connected · $notice"
        val list = data.getJSONArray("windows")
        val snapshot = list.toString()
        if (previous != snapshot) {
            previous = snapshot
            for ((i, window) in list.objects().withIndex()) {
                val target = window.string("target")
                var key = windows.getChildAt(i) as? Button
                if (key == null || key.tag != target) {
                    if (key != null) windows.removeViewAt(i)
                    key = button("") { action("/window/$target") }
                    key.gravity = Gravity.START or Gravity.CENTER_VERTICAL; key.tag = target
                    windows.addView(key, i, params(-1, dp(66)).apply { bottomMargin = dp(6) })
                }
                val active = window.optBoolean("active")
                key.text = (if (active) "●  " else "") + window.string("name") + "\n" + window.string("detail")
                key.setTextColor(if (active) pink else Color.WHITE); key.isSelected = active
            }
            if (windows.childCount > list.length()) windows.removeViews(list.length(), windows.childCount - list.length())
        }
        controls(true)
    }
    private fun controls(enabled: Boolean) {
        connected = enabled; dictate.isEnabled = enabled; dictate.alpha = if (enabled) 1f else .45f
        for (i in 0 until windows.childCount) windows.getChildAt(i).isEnabled = enabled
        for (i in 0 until pins.childCount) {
            val row = pins.getChildAt(i) as? LinearLayout ?: continue
            for (j in 0 until row.childCount) row.getChildAt(j).isEnabled = enabled
        }
    }
    override fun onSaveInstanceState(out: Bundle) { super.onSaveInstanceState(out); out.putInt("page", page) }
    override fun onResume() { super.onResume(); visible = true; refreshState() }
    override fun onPause() { visible = false; generation++; pending.clear(); ui.removeCallbacks(refresh); super.onPause() }
    override fun onDestroy() { commands.shutdownNow(); reader.shutdownNow(); config.shutdownNow(); super.onDestroy() }
}
