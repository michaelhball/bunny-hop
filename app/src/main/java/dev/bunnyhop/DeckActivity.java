package dev.bunnyhop;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.widget.*;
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
    private Button mic;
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
        LinearLayout root = column();
        root.setBackgroundColor(PAPER);
        root.setPadding(dp(18), dp(12), dp(18), dp(12));
        setContentView(root);

        LinearLayout header = new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        root.addView(header);
        TextView title = label(getString(R.string.app_name), 32);
        title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        Button pair = button("Pair Mac", CARD);
        pair.setOnClickListener(v -> pair());
        header.addView(pair);
        status = label("Pair with your Mac", 14);
        root.addView(status);
        shortcuts = column();
        root.addView(shortcuts);
        appRow("Terminal", "Codex");
        appRow("Slack", "Browser");
        root.addView(label("tmux windows", 20));
        ScrollView scroll = new ScrollView(this);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        windows = column();
        scroll.addView(windows);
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
                generation++;
                pending.clear();
                enableControls(false);
                ui.removeCallbacks(refresh);
                refreshState();
            }).setNegativeButton("Cancel", null).show();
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
        int session = generation;
        commands.execute(() -> {
            Exception failure = null;
            try {
                api(action, true, credential);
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
        String credential = code;
        reader.execute(() -> {
            JSONObject data = null;
            Exception failure = null;
            try {
                data = api("/state", false, credential);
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

    private JSONObject api(String route, boolean post, String credential) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL("http://127.0.0.1:47831" + route).openConnection();
        try {
            conn.setConnectTimeout(2000);
            conn.setReadTimeout(6000);
            conn.setInstanceFollowRedirects(false);
            conn.setRequestProperty("Authorization", "Bearer " + credential);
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
                item.setTag(target);
                item.setOnClickListener(v -> request("/window/" + target));
                LinearLayout.LayoutParams layout = new LinearLayout.LayoutParams(-1, -2);
                layout.setMargins(0, 0, 0, dp(6));
                windows.addView(item, i, layout);
            }
            boolean active = window.optBoolean("active");
            String title = (active ? "●  " : "") + window.optString("name") + "\n" + window.optString("detail");
            if (!title.contentEquals(item.getText())) item.setText(title);
            item.setTextColor(active ? PINK : Color.WHITE);
        }
        int extra = windows.getChildCount() - list.length();
        if (extra > 0) windows.removeViews(list.length(), extra);
    }

    private void enableControls(boolean enabled) {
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
