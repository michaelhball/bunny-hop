package dev.bunnyhop;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.RelativeSizeSpan;
import android.text.style.StyleSpan;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.widget.*;
import android.view.WindowInsets;
import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class DeckActivity extends Activity {
    private static final int PAPER = Color.rgb(25, 22, 30);
    private static final int CARD = Color.rgb(54, 46, 60);
    private static final int PINK = Color.rgb(255, 195, 220);
    private final ExecutorService commands = Executors.newSingleThreadExecutor();
    private final ExecutorService reader = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private LinearLayout windows, shortcuts;
    private Button mic, setup, tmuxPage, tabsPage;
    private LinearLayout pinned;
    private ViewFlipper pages;
    private boolean connected;
    private String source;
    private TextView status;
    private String code, previous = "";
    private final ArrayDeque<String> pending = new ArrayDeque<>();
    private boolean visible, reading, sending;
    private int generation;
    private long revision;
    private final Runnable refresh = this::refreshState;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        code = getPreferences(0).getString("code", "");
        source = getPreferences(0).getString("tmuxSource", "");
        LinearLayout root = column();
        root.setBackgroundColor(PAPER);
        root.setPadding(dp(18), dp(12), dp(18), dp(12));
        if (android.os.Build.VERSION.SDK_INT >= 35) {
            root.setOnApplyWindowInsetsListener((view, insets) -> {
                android.graphics.Insets bars = insets.getInsets(
                    WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                view.setPadding(dp(18) + bars.left, dp(12) + bars.top,
                                dp(18) + bars.right, dp(12) + bars.bottom);
                return insets;
            });
        }
        setContentView(root);

        LinearLayout header = new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        root.addView(header);
        TextView title = label(getString(R.string.app_name), 32);
        title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        setup = button(code.isEmpty() ? "Pair Mac" : "Setup", CARD);
        setup.setOnClickListener(v -> {
            if (code.isEmpty()) pair();
            else openSetup();
        });
        header.addView(setup);
        status = label("Pair with your Mac", 14);
        root.addView(status);
        shortcuts = column();

        LinearLayout navigation = new LinearLayout(this);
        LinearLayout.LayoutParams navLayout = new LinearLayout.LayoutParams(-1, -2);
        navLayout.setMargins(0, dp(4), 0, dp(10));
        root.addView(navigation, navLayout);
        tmuxPage = button("tmux windows", CARD);
        tabsPage = button("Pinned tabs", CARD);
        for (Button tab : new Button[]{tmuxPage, tabsPage}) {
            LinearLayout.LayoutParams entry = new LinearLayout.LayoutParams(0, dp(48), 1);
            entry.setMargins(tab == tabsPage ? dp(3) : 0, 0, tab == tmuxPage ? dp(3) : 0, 0);
            navigation.addView(tab, entry);
        }
        pages = new HopPages();
        root.addView(pages, new LinearLayout.LayoutParams(-1, 0, 1));
        windows = addPage();
        pinned = addPage();
        tmuxPage.setOnClickListener(v -> showPage(0));
        tabsPage.setOnClickListener(v -> showPage(1));
        showPage(state == null ? 0 : state.getInt("page"));
        renderPins();
        root.addView(shortcuts);
        appRow("Terminal", "Codex", "Slack", "Browser");
        mic = button("Toggle Mac microphone", PINK);
        mic.setTextColor(PAPER);
        mic.setOnClickListener(v -> request("/mic"));
        root.addView(mic, new LinearLayout.LayoutParams(-1, dp(64)));
        enableControls(false);
    }

    private void appRow(String... apps) {
        LinearLayout row = new LinearLayout(this);
        shortcuts.addView(row);
        for (String app : apps) {
            Button key = button(app, CARD);
            key.setPadding(dp(2), dp(4), dp(2), dp(4));
            key.setOnClickListener(v -> request("/app/" + app.toLowerCase(Locale.ROOT)));
            LinearLayout.LayoutParams layout = new LinearLayout.LayoutParams(0, dp(52), 1);
            layout.setMargins(dp(2), dp(3), dp(2), dp(3));
            row.addView(key, layout);
        }
    }

    private void pair() {
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setHint("Code shown by the Mac bridge");
        input.setInputType(android.text.InputType.TYPE_CLASS_TEXT |
                           android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        new AlertDialog.Builder(this).setTitle("Pair with Mac").setView(input)
            .setPositiveButton("Connect", (dialog, which) -> {
                code = input.getText().toString().trim().toLowerCase(Locale.ROOT);
                getPreferences(0).edit().putString("code", code).apply();
                setup.setText(code.isEmpty() ? "Pair Mac" : "Setup");
                generation++;
                pending.clear();
                enableControls(false);
                ui.removeCallbacks(refresh);
                refreshState();
            }).setNegativeButton("Cancel", null).show();
    }

    private LinearLayout addPage() {
        ScrollView scroll = new ScrollView(this);
        pages.addView(scroll);
        LinearLayout page = column();
        scroll.addView(page);
        return page;
    }

    private void showPage(int page) {
        pages.setDisplayedChild(page);
        tmuxPage.setTextColor(page == 0 ? PINK : Color.WHITE);
        tabsPage.setTextColor(page == 1 ? PINK : Color.WHITE);
        tmuxPage.setSelected(page == 0);
        tabsPage.setSelected(page == 1);
    }

    private class HopPages extends ViewFlipper {
        private float startX, startY;
        HopPages() { super(DeckActivity.this); }
        @Override public boolean onInterceptTouchEvent(MotionEvent event) {
            if (event.getActionMasked() == MotionEvent.ACTION_DOWN) {
                startX = event.getX();
                startY = event.getY();
            }
            float dx = Math.abs(event.getX() - startX);
            return event.getActionMasked() == MotionEvent.ACTION_MOVE
                && dx > dp(30) && dx > 1.5f * Math.abs(event.getY() - startY);
        }
        @Override public boolean performClick() {
            super.performClick();
            return true;
        }
        @Override public boolean onTouchEvent(MotionEvent event) {
            if (event.getActionMasked() == MotionEvent.ACTION_UP) {
                float dx = event.getX() - startX;
                if (Math.abs(dx) > dp(45)) showPage(dx < 0 ? 1 : 0);
                else performClick();
            }
            return true;
        }
    }

    @Override public void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putInt("page", pages.getDisplayedChild());
    }

    private void openSetup() {
        String[] choices = {"Choose tmux tab", "Edit pinned tabs", "Pair Mac"};
        new AlertDialog.Builder(this).setTitle("Setup").setItems(choices, (dialog, index) -> {
            if (index == 2) pair();
            else loadTabs(index == 0);
        }).show();
    }

    private void loadTabs(boolean chooseSource) {
        String credential = code;
        int session = generation;
        status.setText("Finding iTerm tabs…");
        reader.execute(() -> {
            try {
                JSONArray list = api("/tabs", false, credential, "").getJSONArray("tabs");
                ui.post(() -> {
                    if (visible && session == generation) showPicker(list, chooseSource);
                });
            } catch (Exception ex) {
                ui.post(() -> {
                    if (visible && session == generation)
                        new AlertDialog.Builder(this).setTitle("Couldn’t load iTerm tabs")
                            .setMessage(ex.getMessage()).setPositiveButton("OK", null).show();
                });
            }
        });
    }

    private JSONArray savedPins() {
        try {
            return new JSONArray(getPreferences(0).getString("pins", "[]"));
        } catch (JSONException ex) {
            return new JSONArray();
        }
    }

    private String tabLabel(JSONObject tab) {
        return tab.optString("name") + " · " + tab.optString("location");
    }

    private void renderPins() {
        pinned.removeAllViews();
        JSONArray pins = savedPins();
        if (pins.length() == 0) pinned.addView(label("Choose tabs in Setup to pin them here.", 16));
        for (int i = 0; i < pins.length(); i++) {
            JSONObject tab = pins.optJSONObject(i);
            Button key = button(tabLabel(tab), CARD);
            key.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
            key.setMinHeight(dp(60));
            key.setOnClickListener(v -> request("/tab/" + tab.optString("id")));
            key.setEnabled(connected);
            LinearLayout.LayoutParams entry = new LinearLayout.LayoutParams(-1, -2);
            entry.bottomMargin = dp(6);
            pinned.addView(key, entry);
        }
    }

    private void showPicker(JSONArray list, boolean chooseSource) {
        java.util.ArrayList<JSONObject> tabs = new java.util.ArrayList<>();
        java.util.ArrayList<String> labels = new java.util.ArrayList<>();
        if (chooseSource) labels.add("Automatic (single tmux client)");
        for (int i = 0; i < list.length(); i++) {
            JSONObject tab = list.optJSONObject(i);
            if (!chooseSource || tab.optBoolean("tmux")) {
                tabs.add(tab);
                labels.add(tabLabel(tab));
            }
        }
        String[] names = labels.toArray(new String[0]);
        AlertDialog.Builder picker = new AlertDialog.Builder(this)
            .setNegativeButton("Cancel", null);
        if (chooseSource) {
            int selected = source.isEmpty() ? 0 : -1;
            for (int i = 0; i < tabs.size(); i++)
                if (source.equals(tabs.get(i).optString("id"))) selected = i + 1;
            picker.setTitle("Tab running tmux").setSingleChoiceItems(names, selected, (dialog, i) -> {
                source = i == 0 ? "" : tabs.get(i - 1).optString("id");
                getPreferences(0).edit().putString("tmuxSource", source).apply();
                generation++;
                pending.clear();
                enableControls(false);
                dialog.dismiss();
                showPage(0);
                refreshState();
            });
        } else {
            java.util.HashSet<String> ids = new java.util.HashSet<>();
            JSONArray pins = savedPins();
            for (int i = 0; i < pins.length(); i++) ids.add(pins.optJSONObject(i).optString("id"));
            boolean[] checked = new boolean[tabs.size()];
            for (int i = 0; i < tabs.size(); i++) checked[i] = ids.contains(tabs.get(i).optString("id"));
            picker.setTitle("Pin iTerm tabs").setMultiChoiceItems(names, checked,
                (dialog, i, enabled) -> checked[i] = enabled).setPositiveButton("Save", (dialog, which) -> {
                    JSONArray saved = new JSONArray();
                    for (int i = 0; i < tabs.size(); i++) if (checked[i]) saved.put(tabs.get(i));
                    getPreferences(0).edit().putString("pins", saved.toString()).apply();
                    renderPins();
                    showPage(1);
                });
        }
        picker.show();
    }

    private void request(String action) {
        if (!visible || code.isEmpty()) return;
        pending.addLast(action);
        revision++;
        ui.removeCallbacks(refresh);
        sendNext();
    }

    private void sendNext() {
        if (sending || pending.isEmpty()) return;
        sending = true;
        String action = pending.removeFirst();
        String credential = code;
        String selectedSource = source;
        int session = generation;
        commands.execute(() -> {
            Exception failure = null;
            try {
                api(action, true, credential, selectedSource);
            } catch (Exception ex) {
                failure = ex;
            }
            Exception result = failure;
            ui.post(() -> {
                sending = false;
                if (visible && session == generation && result != null) {
                    pending.clear();
                    showError(result);
                    Toast.makeText(this, status.getText(), Toast.LENGTH_LONG).show();
                }
                if (!pending.isEmpty()) sendNext();
                else scheduleRefresh(0);
            });
        });
    }

    private void scheduleRefresh(long delay) {
        ui.removeCallbacks(refresh);
        if (visible && !code.isEmpty()) ui.postDelayed(refresh, delay);
    }

    private void refreshState() {
        if (!visible || reading || sending || code.isEmpty()) return;
        reading = true;
        int session = generation;
        long atStart = revision;
        String selectedSource = source;
        String credential = code;
        reader.execute(() -> {
            JSONObject data = null;
            Exception failure = null;
            try {
                data = api("/state", false, credential, selectedSource);
            } catch (Exception ex) {
                failure = ex;
            }
            JSONObject state = data;
            Exception result = failure;
            ui.post(() -> {
                reading = false;
                if (!visible || sending) return;
                if (atStart != revision || session != generation) {
                    scheduleRefresh(0);
                    return;
                }
                if (result == null) render(state);
                else showError(result);
                scheduleRefresh(1500);
            });
        });
    }

    private void showError(Exception ex) {
        enableControls(false);
        status.setText(ex instanceof IOException && !(ex instanceof ApiError)
            ? "Mac offline · check bridge and ADB connection" : ex.getMessage());
    }

    private static class ApiError extends IOException {
        ApiError(String message) { super(message); }
    }

    private JSONObject api(String route, boolean post, String credential, String selectedSource) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL("http://127.0.0.1:47831" + route).openConnection();
        try {
            conn.setConnectTimeout(2000);
            conn.setReadTimeout(6000);
            conn.setInstanceFollowRedirects(false);
            conn.setRequestProperty("Authorization", "Bearer " + credential);
            if (!selectedSource.isEmpty()) conn.setRequestProperty("X-Bunny-Hop-Source", selectedSource);
            conn.setRequestMethod(post ? "POST" : "GET");
            if (post) {
                conn.setDoOutput(true);
                conn.setFixedLengthStreamingMode(0);
                conn.getOutputStream().close();
            }
            int result = conn.getResponseCode();
            InputStream stream = result == 200 ? conn.getInputStream() : conn.getErrorStream();
            if (stream == null) throw new ApiError("Mac bridge returned HTTP " + result);
            try (BufferedReader in = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
                StringBuilder body = new StringBuilder();
                String line;
                while ((line = in.readLine()) != null) body.append(line);
                JSONObject data = new JSONObject(body.toString());
                if (result != 200) throw new ApiError(data.optString("error", "Mac bridge error"));
                return data;
            }
        } catch (Exception ex) {
            conn.disconnect();
            throw ex;
        }
    }

    private void render(JSONObject data) {
        String notice = data.optString("notice");
        status.setText(notice.isEmpty() ? "Mac connected" : "Mac connected · " + notice);
        JSONArray list = data.optJSONArray("windows");
        if (list != null) {
            String snapshot = list.toString();
            if (!previous.equals(snapshot)) {
                previous = snapshot;
                updateWindows(list);
            }
        }
        enableControls(true);
    }

    private void updateWindows(JSONArray list) {
        for (int i = 0; i < list.length(); i++) {
            JSONObject window = list.optJSONObject(i);
            String target = window.optString("target");
            Button item = (Button) windows.getChildAt(i);
            if (item == null || !target.equals(item.getTag())) {
                if (item != null) windows.removeViewAt(i);
                item = button("", CARD);
                item.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
                item.setMinHeight(dp(66));
                item.setTag(target);
                item.setOnClickListener(v -> request("/window/" + target));
                LinearLayout.LayoutParams layout = new LinearLayout.LayoutParams(-1, -2);
                layout.setMargins(0, 0, 0, dp(6));
                windows.addView(item, i, layout);
            }
            boolean active = window.optBoolean("active");
            String title = (active ? "●  " : "") + window.optString("name") + "\n" + window.optString("detail");
            if (!title.contentEquals(item.getText())) {
                SpannableString styled = new SpannableString(title);
                int split = title.indexOf('\n');
                styled.setSpan(new StyleSpan(Typeface.BOLD), 0, split, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                styled.setSpan(new RelativeSizeSpan(1.22f), 0, split, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                styled.setSpan(new RelativeSizeSpan(.9f), split + 1, title.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                item.setText(styled);
            }
            item.setSelected(active);
            item.setTextColor(active ? PINK : Color.WHITE);
        }
        int extra = windows.getChildCount() - list.length();
        if (extra > 0) windows.removeViews(list.length(), extra);
    }

    private void enableControls(boolean enabled) {
        connected = enabled;
        for (int i = 0; i < pinned.getChildCount(); i++) pinned.getChildAt(i).setEnabled(enabled);
        mic.setEnabled(enabled);
        mic.setAlpha(enabled ? 1f : .45f);
        for (int i = 0; i < shortcuts.getChildCount(); i++) {
            LinearLayout row = (LinearLayout) shortcuts.getChildAt(i);
            for (int j = 0; j < row.getChildCount(); j++) row.getChildAt(j).setEnabled(enabled);
        }
        for (int i = 0; i < windows.getChildCount(); i++) windows.getChildAt(i).setEnabled(enabled);
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private LinearLayout column() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        return layout;
    }
    private TextView label(String text, int size) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(size);
        view.setTextColor(Color.WHITE);
        view.setPadding(0, dp(6), 0, dp(8));
        return view;
    }
    private Button button(String text, int color) {
        Button view = new Button(this);
        view.setText(text);
        view.setAllCaps(false);
        view.setTextColor(ColorStateList.valueOf(Color.WHITE));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(color);
        bg.setCornerRadius(dp(12));
        view.setBackground(new android.graphics.drawable.RippleDrawable(
                ColorStateList.valueOf(0x44ffffff), bg, null));
        view.setPadding(dp(12), dp(7), dp(12), dp(7));
        return view;
    }
    @Override protected void onResume() {
        super.onResume();
        visible = true;
        refreshState();
    }
    @Override protected void onPause() {
        visible = false;
        generation++;
        pending.clear();
        ui.removeCallbacks(refresh);
        super.onPause();
    }
    @Override protected void onDestroy() {
        commands.shutdownNow();
        reader.shutdownNow();
        super.onDestroy();
    }
}
