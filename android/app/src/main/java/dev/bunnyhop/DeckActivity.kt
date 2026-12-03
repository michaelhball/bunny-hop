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
import android.text.TextUtils
import com.google.zxing.client.android.Intents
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
    private var actionNotice = ""
    private var tmuxNotice = ""
    private data class Command(val route: String, val body: JSONObject?)
    private val pending = ArrayDeque<Command>()
    private val icons by lazy { AppIcons(java.io.File(cacheDir, "app-icons")) }
    private val reader = Executors.newSingleThreadExecutor()
    private val commands = Executors.newSingleThreadExecutor()
    private val config = Executors.newSingleThreadExecutor()
    private val ui = Handler(Looper.getMainLooper())
    private val refresh = Runnable { refreshState() }
    private lateinit var setup: Button
    private lateinit var addButton: Button
    private lateinit var status: TextView
    private lateinit var indicator: View
    private lateinit var nav: LinearLayout
    private lateinit var navScroll: HorizontalScrollView
    private lateinit var surface: PageSurface
    private lateinit var windows: LinearLayout
    private lateinit var pins: LinearLayout
    private val windowTiles = mutableMapOf<String, WindowTile>()
    private lateinit var dictate: Button
    private var columns = 1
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
        title.maxLines = 1
        title.ellipsize = TextUtils.TruncateAt.END
        val brand = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
        brand.addView(title, params(-2, -2))
        indicator = View(this).apply { importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES }
        brand.addView(indicator, params(dp(10), dp(10)).apply { marginStart = dp(8) })
        header.addView(brand, LinearLayout.LayoutParams(0, -2, 1f))
        addButton = button("+") { addMenu() }.apply {
            textSize = 25f; contentDescription = "Add a button"; tooltipText = contentDescription
            setPadding(0, 0, 0, 0)
        }
        header.addView(addButton, params(dp(48), dp(48)).apply { marginEnd = dp(6) })
        setup = button(if (mac == null) "Pair Mac" else "Setup") { if (mac == null) pairingMenu() else openSetup() }
        header.addView(setup); root.addView(header)
        status = label("", 14, muted).apply { visibility = View.GONE }
        root.addView(status, params().apply { topMargin = dp(6) })
        navScroll = HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false }
        nav = LinearLayout(this); navScroll.addView(nav); root.addView(navScroll, params().apply { topMargin = dp(10) })
        surface = PageSurface(); root.addView(surface, LinearLayout.LayoutParams(-1, 0, 1f).apply {
            topMargin = dp(12); bottomMargin = dp(8)
        })
        val content = column()
        pins = column(); content.addView(pins)
        windows = column(); content.addView(windows)
        surface.addView(ScrollView(this).apply { addView(content); isFillViewport = true })
        surface.addOnLayoutChangeListener { _, left, _, right, _, _, _, _, _ ->
            val minWidth = dp((300 * resources.configuration.fontScale.coerceAtLeast(1f)).roundToInt())
            val next = if (right - left >= minWidth) 2 else 1
            if (next != columns) {
                columns = next
                renderPins()
            }
        }
        dictate = button("Dictate", pink) { action("/mic") }
        dictate.contentDescription = "Dictate · toggle the Mac microphone"
        root.addView(dictate, params(-1, dp(60)))
        showPage(state?.getInt("page") ?: prefs.getInt("currentPage", 0))
        controls(false)
        if (state == null && intent.action == Intent.ACTION_VIEW) confirmPair(intent.dataString.orEmpty())
    }

    private fun newPage() {
        menu("Add a page", listOf("Blank page", "Live tmux windows")) { choice ->
            val live = choice == 1
            input("Name this page", if (live) "tmux" else "") {
                deck.add(it, live); showPage(deck.count - 1)
            }
        }
    }
    private fun showPage(index: Int) {
        page = if (deck.count == 0) -1 else index.coerceIn(0, deck.count - 1)
        if (prefs.getInt("currentPage", -1) != page) prefs.edit().putInt("currentPage", page).apply()
        addButton.visibility = if (page >= 0) View.VISIBLE else View.GONE
        windows.visibility = if (deck.live(page)) View.VISIBLE else View.GONE
        if (connected) notice(pageNotice())
        (surface.getChildAt(0) as ScrollView).scrollTo(0, 0)
        nav.removeAllViews()
        for (i in 0 until deck.count) {
            val tab = button(deck.title(i), if (i == page) pink else card) { showPage(i) }
            tab.isSelected = i == page
            tab.setOnLongClickListener { editPage(i); true }
            nav.addView(tab, params(-2, dp(46)).apply { rightMargin = dp(6) })
            if (i == page) navScroll.post { navScroll.smoothScrollTo(tab.left - dp(6), 0) }
        }
        val newPage = button(if (page < 0) "+  Add your first page" else "+") { newPage() }.apply {
            contentDescription = "Add a page"; tooltipText = contentDescription
        }
        nav.addView(newPage, params(if (page < 0) -2 else dp(48), dp(48)))
        renderPins()
    }
    private inner class PageSurface : FrameLayout(this@DeckActivity) {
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
    private fun layoutTiles(container: LinearLayout, tiles: List<View>) {
        container.removeAllViews()
        val count = columns
        for (group in tiles.chunked(count)) {
            val row = LinearLayout(this).apply { isBaselineAligned = false }
            for (i in 0 until count) {
                val tile = group.getOrNull(i) ?: Space(this)
                (tile.parent as? LinearLayout)?.removeView(tile)
                row.addView(tile, LinearLayout.LayoutParams(0, -1, 1f).apply {
                    if (i > 0) marginStart = dp(7)
                })
            }
            container.addView(row, params().apply { bottomMargin = dp(7) })
        }
    }

    private open inner class Tile : LinearLayout(this@DeckActivity) {
        init {
            background = RippleDrawable(ColorStateList.valueOf(0x33ffffff), background(card), null)
            gravity = Gravity.CENTER_VERTICAL
            minimumHeight = dp(76)
            setPadding(dp(12), dp(9), dp(12), dp(9))
            isFocusable = true
        }
        override fun getAccessibilityClassName(): CharSequence = Button::class.java.name
    }

    private fun tileTitle() = label("", 18).apply {
        setTypeface(typeface, Typeface.BOLD); maxLines = 2; ellipsize = TextUtils.TruncateAt.END
    }

    private inner class WindowTile(val target: String) : Tile() {
        var pinRoute = ""
            private set
        private val title = tileTitle()
        private val detail = label("", 12, muted).apply { maxLines = 2; ellipsize = TextUtils.TruncateAt.END }
        private var name = ""
        init {
            orientation = LinearLayout.VERTICAL
            addView(title); addView(detail)
            setOnClickListener { action("/window/$target") }
            setOnLongClickListener {
                renameWindow("/window/$target", name); true
            }
        }
        fun update(window: JSONObject) {
            pinRoute = window.string("pinRoute")
            name = window.string("name")
            val active = window.optBoolean("active")
            title.text = (if (active) "●  " else "") + name
            title.setTextColor(if (active) pink else Color.WHITE)
            detail.text = window.string("detail")
            isSelected = active
            contentDescription = "$name, ${detail.text}"
        }
    }

    private fun renderPins() {
        if (page < 0) { pins.removeAllViews(); return }
        val tiles = deck.pins(page).objects().mapIndexed { index, entry ->
            val route = entry.string("route")
            val name = entry.string("label")
            val kind = entry.string("kind")
            val tile = Tile().apply {
                contentDescription = "$name, $kind"
                setOnClickListener { action(route) }
                setOnLongClickListener { editPin(index); true }
                isEnabled = connected
            }
            val app = if (route.startsWith("/apps/")) route.removePrefix("/apps/").substringBefore('/') else ""
            val title = tileTitle().apply { text = name }
            if (app.isNotEmpty()) {
                val icon = ImageView(this).apply {
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                    scaleType = ImageView.ScaleType.FIT_CENTER
                    visibility = View.GONE
                }
                tile.addView(icon, params(dp(36), dp(36)).apply { marginEnd = dp(8) })
                tile.addView(title, params(0, -2).apply { weight = 1f })
                mac?.let { connection ->
                    icons.load(connection, app) { bitmap ->
                        if (mac === connection) { icon.setImageBitmap(bitmap); icon.visibility = View.VISIBLE }
                    }
                }
            } else {
                tile.orientation = LinearLayout.VERTICAL
                tile.addView(label(kind, 12, pink)); tile.addView(title)
            }
            tile
        }
        layoutTiles(pins, tiles)
        layoutLiveWindows()
    }

    private fun layoutLiveWindows() {
        if (!deck.live(page)) return
        val pinned = deck.pins(page).objects().map { it.string("route") }.toSet()
        layoutTiles(windows, windowTiles.values.filter { it.pinRoute !in pinned })
    }

    private fun editPage(target: Int) {
        val toggle = if (deck.live(target)) "Hide live tmux windows" else "Show live tmux windows"
        menu(deck.title(target), listOf("Rename page", toggle, "Delete page")) { choice ->
            if (choice == 0) {
                input("Rename page", deck.title(target)) { deck.rename(target, it); showPage(page) }
            } else if (choice == 1) {
                deck.setLive(target, !deck.live(target)); showPage(page)
            } else {
                AlertDialog.Builder(this).setTitle("Delete " + deck.title(target) + "?")
                    .setMessage("This removes the page and its buttons.").setNegativeButton("Cancel", null)
                    .setPositiveButton("Delete") { _, _ ->
                        deck.delete(target); showPage(if (page >= target) page - 1 else page)
                    }.show()
            }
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
        val dialog = AlertDialog.Builder(this).setTitle(title).setView(field).setPositiveButton("Save") { _, _ ->
            field.text.toString().trim().takeIf { it.isNotEmpty() }?.let(accept)
        }.setNegativeButton("Cancel", null).create()
        dialog.window?.setSoftInputMode(android.view.WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE)
        dialog.show()
        field.requestFocus(); field.selectAll()
    }
    private fun openSetup() {
        val choices = listOf("Choose tmux tab", "Pair Mac", "Connection details")
        menu("Setup", choices) { index -> when (choices[index]) {
            "Choose tmux tab" -> load("/tabs") { result ->
                val tabs = result.getJSONArray("tabs").objects().filter { it.optBoolean("tmux") }
                menu("Tab running tmux", listOf("Automatic (single tmux client)") + tabs.map(::tabLabel)) { i ->
                    source = if (i == 0) "" else tabs[i - 1].string("id")
                    prefs.edit().putString("tmuxSource", source).apply()
                    generation++; pending.clear(); controls(false); showPage(page); refreshState()
                }
            }
            "Connection details" -> mac?.let {
                message("Connection details", "Local network\n${it.cipherSuite ?: "Waiting for a secure connection"}")
            }
            else -> pairingMenu()
        } }
    }
    private fun addMenu() {
        if (mac == null) { pairingMenu(); return }
        val target = page
        val choices = mutableListOf("Mac app or window", "iTerm tab")
        if (!deck.live(target)) choices.add("tmux window")
        menu("Add to " + deck.title(target), choices) { choice ->
            if (choice == 0) chooseApp(target)
            else if (choice == 2) load("/state", source) { data ->
                val items = data.getJSONArray("windows").objects()
                if (items.isEmpty()) message("tmux windows", data.string("notice").ifEmpty { "No tmux windows are available." })
                else menu("Choose tmux window", items.map { it.string("name") + " · " + it.string("detail") }) { i ->
                    val w = items[i]
                    if (w.has("pinRoute")) add(target, w.string("name"), "tmux window", w.string("pinRoute"))
                    else message("Update bunny hop on your Mac", "Individual tmux shortcuts need the 0.4 Mac companion.")
                }
            } else load("/tabs") { data ->
                val tabs = data.getJSONArray("tabs").objects()
                menu("Choose iTerm tab", tabs.map(::tabLabel)) { k ->
                    add(target, tabs[k].string("name"), "iTerm tab", "/tab/" + tabs[k].string("id"))
                }
            }
        }
    }

    private fun chooseApp(target: Int) {
        val connection = mac ?: return
        val session = generation
        var apps = emptyList<JSONObject>()
        val labels = ArrayAdapter<String>(this, android.R.layout.simple_list_item_1)
        val picker = AlertDialog.Builder(this).setTitle("Open Mac apps")
            .setAdapter(labels) { _, i -> appMenu(target, apps[i]) }
            .setNeutralButton("Refresh", null).setNegativeButton("Cancel", null).show()
        val refreshButton = picker.getButton(AlertDialog.BUTTON_NEUTRAL)
        fun reload() {
            refreshButton.isEnabled = false
            picker.setTitle("Loading open apps…")
            config.execute {
                val result = runCatching { connection.request("/apps").getJSONArray("items").objects()
                    .filter { it.optBoolean("running", true) }.sortedBy { it.string("name").lowercase() } }
                ui.post {
                    if (isDestroyed || !picker.isShowing) return@post
                    if (!visible || session != generation) { picker.dismiss(); return@post }
                    refreshButton.isEnabled = true
                    result.onSuccess { latest ->
                        apps = latest
                        labels.clear(); labels.addAll(apps.map { it.string("name") })
                        picker.setTitle(if (apps.isEmpty()) "No open Mac apps" else "Open Mac apps")
                    }.onFailure { picker.setTitle("Couldn’t load open apps"); message("Mac apps", errorText(it)) }
                }
            }
        }
        refreshButton.setOnClickListener { reload() }
        reload()
    }

    private fun appMenu(target: Int, app: JSONObject) {
        val id = app.string("id")
        val name = app.string("name")
        val route = "/apps/$id"
        val choices = mutableListOf("Pin whole app", "Choose a window…")
        if (id == "com.openai.codex" || id == "com.anthropic.claudefordesktop") choices.add("Choose a chat…")
        menu(name, choices) { i -> when (i) {
            0 -> add(target, name, "Mac app", route)
            1 -> load(route) { result ->
                val wins = result.getJSONArray("items").objects()
                if (wins.isEmpty()) message(name, "No open windows available.")
                else menu("Windows in $name", wins.mapIndexed { n, w -> "${n + 1}. ${w.string("name")}" }) { n ->
                    val w = wins[n]
                    input("Name this window", w.string("name")) { add(target, it, "$name window", "$route/" + w.string("id")) }
                }
            }
            else -> if (id == "com.openai.codex") load("/chats/codex") { result ->
                val chats = result.getJSONArray("items").objects()
                menu("Codex chats", chats.map { it.string("name") } + "Use a copied Codex chat link…") { k ->
                    if (k == chats.size) copiedChat(target, "codex", name)
                    else add(target, chats[k].string("name"), "Codex chat", "/chat/codex/" + chats[k].string("id"))
                }
            } else copiedChat(target, "claude", name)
        } }
    }

    private fun copiedChat(target: Int, app: String, name: String) {
        AlertDialog.Builder(this).setTitle("Pin a $name chat")
            .setMessage("Copy the conversation link on your Mac, then use it to create this button.")
            .setNegativeButton("Cancel", null).setPositiveButton("Use copied link") { _, _ ->
                load("/chats/clipboard") { data ->
                    if (data.string("app") != app) message("$name chat", "Copy a $name conversation link on your Mac.")
                    else input("Name this button", "$name chat") { add(target, it, "$name chat", "/chat/$app/" + data.string("id")) }
                }
            }.show()
    }

    private fun tabLabel(tab: JSONObject) = tab.string("name") + " · " + tab.string("location")
    private fun add(target: Int, name: String, kind: String, route: String) {
        deck.addPin(target, pin(name, kind, route)); showPage(target)
    }
    private fun renameWindow(route: String, name: String) {
        val session = generation
        input("Rename tmux window", name) { value ->
            if (session == generation && value != name) action("$route/rename", JSONObject().put("name", value))
        }
    }
    private fun editPin(index: Int) {
        val entries = deck.pins(page)
        val entry = entries.getJSONObject(index)
        val route = entry.string("route")
        val tmux = route.startsWith("/tmux/")
        menu(entry.string("label"), listOf(if (tmux) "Rename tmux window" else "Rename", "Remove button")) { i ->
            if (i == 0 && tmux) renameWindow(route, entry.string("label"))
            else if (i == 0) input("Button name", entry.string("label")) {
                entry.put("label", it); deck.save(); renderPins()
            } else { entries.remove(index); deck.save(); renderPins() }
        }
    }
    private fun load(path: String, tmuxSource: String = "", ready: (JSONObject) -> Unit) {
        val connection = mac ?: return
        val session = generation
        val progress = AlertDialog.Builder(this).setMessage("Loading from Mac…").setNegativeButton("Cancel", null).show()
        config.execute {
            val result = runCatching { connection.request(path, source = tmuxSource) }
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
                0 -> startActivityForResult(Intent(this, PairScannerActivity::class.java).apply {
                    action = "com.google.zxing.client.android.SCAN"
                    putExtra(Intents.Scan.ORIENTATION_LOCKED, false)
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
        AlertDialog.Builder(this).setTitle("Pair with Mac?")
            .setMessage("Connect securely to ${pairing.host} on your local network.")
            .setPositiveButton("Pair") { _, _ -> pair(pairing) }
            .setNegativeButton("Cancel", null).show()
    }
    private fun pair(pairing: Pairing) {
        config.execute {
            val result = runCatching { MacConnection.pair(pairing, prefs) }
            ui.post { if (!isDestroyed) result.fold(::useConnection) { message("Pairing failed", errorText(it)) } }
        }
    }
    private fun useConnection(connection: MacConnection?) {
        generation++; pending.clear(); mac = connection; controls(false)
        setup.text = if (mac == null) "Pair Mac" else "Setup"
        actionNotice = ""; notice(""); renderPins(); refreshState()
    }

    private fun action(route: String, body: JSONObject? = null) {
        if (!visible || !connected) return
        pending.addLast(Command(route, body)); revision++; ui.removeCallbacks(refresh); sendNext()
    }
    private fun sendNext() {
        val connection = mac ?: return
        if (sending || pending.isEmpty()) return
        sending = true
        val command = pending.removeFirst(); val session = generation; val selected = source
        commands.execute {
            val result = runCatching { connection.request(command.route, true, selected, command.body) }
            ui.post {
                sending = false
                if (visible && generation == session) {
                    val failure = result.exceptionOrNull()
                    if (failure != null && failure !is MacError) pending.clear()
                    actionNotice = failure?.let(::errorText).orEmpty()
                    notice(actionNotice)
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
                result.fold(::render) {
                    if (it is MacError && it.status == 401) {
                        prefs.edit().remove("pairedMac").apply()
                        useConnection(null)
                        notice("Disconnected by Mac. Pair again to reconnect.")
                    } else { notice(errorText(it)); controls(false) }
                }
                schedule(1500)
            }
        }
    }
    private fun errorText(error: Throwable) = when (error) {
        is MacError -> error.message ?: "Mac request failed"
        is javax.net.ssl.SSLException -> "Mac identity could not be verified. Scan the Mac’s QR code again."
        is java.io.IOException -> "Mac unavailable · check the local network and VPN local access."
        else -> error.message ?: "Mac request failed"
    }
    private fun render(data: JSONObject) {
        tmuxNotice = data.string("notice")
        notice(pageNotice())
        val list = data.getJSONArray("windows")
        val snapshot = list.toString()
        if (previous != snapshot) {
            previous = snapshot
            val entries = list.objects()
            val targets = entries.map { it.string("target") }
            val changed = windowTiles.keys.toList() != targets ||
                entries.any { windowTiles[it.string("target")]?.pinRoute != it.string("pinRoute") }
            val tiles = entries.map { window ->
                val target = window.string("target")
                (windowTiles[target] ?: WindowTile(target)).apply { update(window) }
            }
            if (changed) {
                windowTiles.clear(); tiles.associateByTo(windowTiles) { it.target }
                layoutLiveWindows()
            }
            if (deck.updateWindowNames(entries)) renderPins()
        }
        if (!connected) renderPins()
        controls(true)
    }
    private fun notice(text: String) {
        status.text = text
        status.visibility = if (text.isEmpty()) View.GONE else View.VISIBLE
    }
    private fun pageNotice() = actionNotice.ifEmpty { if (deck.live(page)) tmuxNotice else "" }
    private fun controls(enabled: Boolean) {
        connected = enabled
        val description = if (enabled) "Connected to Mac" else if (mac == null) "Mac unpaired" else "Mac disconnected"
        if (indicator.contentDescription != description) {
            indicator.contentDescription = description
            indicator.tooltipText = description
            indicator.background = background(if (enabled) Color.rgb(106, 216, 152) else muted, 5)
        }
        dictate.isEnabled = enabled; dictate.alpha = if (enabled) 1f else .45f
        windowTiles.values.forEach { it.isEnabled = enabled }
        for (i in 0 until pins.childCount) {
            val row = pins.getChildAt(i) as LinearLayout
            for (j in 0 until row.childCount) row.getChildAt(j).isEnabled = enabled
        }
    }
    override fun onSaveInstanceState(out: Bundle) { super.onSaveInstanceState(out); out.putInt("page", page) }
    override fun onResume() { super.onResume(); visible = true; refreshState() }
    override fun onPause() { visible = false; generation++; pending.clear(); ui.removeCallbacks(refresh); super.onPause() }
    override fun onDestroy() { icons.close(); commands.shutdownNow(); reader.shutdownNow(); config.shutdownNow(); super.onDestroy() }
}
