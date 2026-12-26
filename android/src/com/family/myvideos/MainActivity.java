package com.family.myvideos;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ActivityInfo;
import android.net.http.SslError;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/** Shows the family's video page and nothing else. */
public class MainActivity extends Activity {
    private SharedPreferences prefs;
    private FrameLayout root;
    private WebView web;
    private View fullscreen;
    private boolean offline; // the "Can't open" page is showing
    private WebChromeClient.CustomViewCallback fullscreenCallback;
    private volatile String server;
    private volatile String currentVideo;
    private final Runnable retry = new Runnable() {
        @Override public void run() { openVideos(); }
    };

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("settings", MODE_PRIVATE);
        root = new FrameLayout(this);
        setContentView(root);
        server = prefs.getString("server", null);
        if (server == null) showSetup();
        else openVideos();
        openSettingsShortcut(getIntent());
    }

    /** Long-press on the app's icon > App settings: works even when the saved address shows a wrong page. */
    private void openSettingsShortcut(Intent intent) {
        if (server != null && "settings".equals(intent.getAction())) askPassword();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        openSettingsShortcut(intent);
    }

    private void openVideos() {
        clear();
        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.page));
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setMediaPlaybackRequiresUserGesture(false);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        // Tells the page to show its "App settings" link
        web.getSettings().setUserAgentString(web.getSettings().getUserAgentString() + " MyVideosApp");
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setWebViewClient(new Guard());
        web.setWebChromeClient(new Fullscreen());
        root.addView(web);
        web.loadUrl(server + "/");
    }

    private void clear() {
        root.removeCallbacks(retry);
        offline = false;
        closeFullscreen();
        root.removeAllViews();
        if (web != null) web.destroy();
        web = null;
    }

    private class Guard extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            String url = request.getUrl().toString();
            if (request.isForMainFrame() && Rules.isHome(server, url) && "/app-settings".equals(request.getUrl().getPath())) {
                askPassword();
                return true;
            }
            return request.isForMainFrame() ? !Rules.isHome(server, url) : !Rules.mayLoad(url, currentVideo);
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            String url = request.getUrl().toString();
            boolean allowed;
            if (request.isForMainFrame()) {
                allowed = Rules.isHome(server, url);
                currentVideo = allowed ? Rules.videoId(url) : null;
            } else {
                allowed = Rules.mayLoad(url, currentVideo);
            }
            if (allowed) return null;
            return new WebResourceResponse("text/plain", "utf-8", 403, "Blocked", null,
                    new ByteArrayInputStream(new byte[0]));
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            CookieManager.getInstance().flush();
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame()) unreachable(view);
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
            // For example a proxy whose video page is down; 404 is one of our own pages
            if (request.isForMainFrame() && response.getStatusCode() >= 502) unreachable(view);
        }

        @Override
        public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
            handler.cancel();
            if (Rules.isHome(server, error.getUrl())) unreachable(view);
        }

        private void unreachable(final WebView view) {
            root.post(new Runnable() {
                @Override public void run() { if (!isDestroyed() && view == web) showOffline(); }
            });
        }

        // Android stops the page's process when memory is low; without this the whole app would close.
        @Override
        public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            if (view == web) root.post(retry);
            return true;
        }
    }

    private class Fullscreen extends WebChromeClient {
        @Override
        public void onShowCustomView(View view, CustomViewCallback callback) {
            closeFullscreen();
            fullscreen = view;
            fullscreenCallback = callback;
            view.setBackgroundColor(0xFF000000);
            root.addView(view);
            setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        }

        @Override
        public void onHideCustomView() {
            closeFullscreen();
        }
    }

    private void closeFullscreen() {
        if (fullscreen == null) return;
        root.removeView(fullscreen);
        fullscreen = null;
        setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED);
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().getDecorView().setSystemUiVisibility(0);
        fullscreenCallback.onCustomViewHidden();
    }

    private void showOffline() {
        LinearLayout page = page("Can't open your videos", "Check the Wi-Fi, then try again.");
        button(page, "Try again", new View.OnClickListener() {
            @Override public void onClick(View v) { openVideos(); }
        });
        button(page, "App settings", new View.OnClickListener() {
            @Override public void onClick(View v) { askPassword(); }
        });
        offline = true;
        root.postDelayed(retry, 15000); // opens by itself once the Wi-Fi is back
    }

    private void showSetup() {
        final String saved = prefs.getString("pin", null);
        LinearLayout page = page("App settings", "The address of your video page, and a password so children can't change it.");
        final EditText address = field(page, "Address, e.g. 192.168.1.5 or https://videos.example.com",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        if (server != null) address.setText(server);
        final EditText password = field(page, saved == null ? "New password, 4 or more characters" : "New password (empty = keep the old one)",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        final Button[] save = new Button[1];
        save[0] = button(page, "Save", new View.OnClickListener() {
            @Override public void onClick(View v) {
                final String typed = Rules.server(address.getText().toString());
                String chosen = password.getText().toString();
                final String code = chosen.isEmpty() && saved != null ? saved : chosen;
                if (typed == null) { address.setError("Enter an address such as 192.168.1.5"); return; }
                if (code.length() < 4) { password.setError("Use at least 4 characters"); return; }
                save[0].setEnabled(false);
                save[0].setText("Checking...");
                new Thread(new Runnable() {
                    @Override public void run() {
                        final boolean found = answers(typed);
                        root.post(new Runnable() {
                            @Override public void run() {
                                if (isDestroyed() || !save[0].isAttachedToWindow()) return;
                                save[0].setEnabled(true);
                                save[0].setText("Save");
                                if (found) save(typed, code);
                                else confirmSave(typed, code);
                            }
                        });
                    }
                }).start();
            }
        });
        if (server != null) button(page, "Cancel", new View.OnClickListener() {
            @Override public void onClick(View v) { openVideos(); }
        });
    }

    /** Is there really a My Videos page at this address? */
    private static boolean answers(String address) {
        try {
            HttpURLConnection connection = (HttpURLConnection) new URL(address + "/health").openConnection();
            connection.setConnectTimeout(5000);
            connection.setReadTimeout(5000);
            try (InputStream in = connection.getInputStream()) {
                byte[] start = new byte[200];
                int count = in.read(start);
                return count > 0 && new String(start, 0, count, "UTF-8").contains("\"ok\": true");
            } finally {
                connection.disconnect();
            }
        } catch (Exception e) {
            return false;
        }
    }

    private void confirmSave(final String address, final String password) {
        new AlertDialog.Builder(this).setTitle("No answer").setMessage("My Videos did not answer at " + address + ". Save it anyway?")
                .setNegativeButton("Change it", null)
                .setPositiveButton("Save anyway", new DialogInterface.OnClickListener() {
                    @Override public void onClick(DialogInterface dialog, int which) { save(address, password); }
                }).show();
    }

    private void save(String address, String password) {
        prefs.edit().putString("server", address).putString("pin", password).apply();
        server = address;
        openVideos();
    }

    private void askPassword() {
        root.removeCallbacks(retry);
        final EditText typed = new EditText(this);
        typed.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        new AlertDialog.Builder(this).setTitle("Password for app settings").setView(typed)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Open", new DialogInterface.OnClickListener() {
                    @Override public void onClick(DialogInterface dialog, int which) { check(typed.getText().toString()); }
                })
                .setOnDismissListener(new DialogInterface.OnDismissListener() {
                    @Override public void onDismiss(DialogInterface dialog) { if (offline && !isDestroyed()) root.postDelayed(retry, 15000); }
                }).show();
    }

    /** Five wrong passwords close the settings for five minutes. */
    private void check(String typed) {
        long now = System.currentTimeMillis(), since = prefs.getLong("wrongSince", 0);
        int wrong = now - since > 5 * 60000 || now < since ? 0 : prefs.getInt("wrong", 0);
        if (wrong >= 5) {
            Toast.makeText(this, "Too many tries. Wait 5 minutes.", Toast.LENGTH_LONG).show();
        } else if (typed.equals(prefs.getString("pin", null))) {
            prefs.edit().remove("wrong").apply();
            showSetup();
        } else {
            prefs.edit().putInt("wrong", wrong + 1).putLong("wrongSince", now).apply();
            Toast.makeText(this, "That password is not right.", Toast.LENGTH_LONG).show();
        }
    }

    private LinearLayout page(String title, String text) {
        clear();
        int pad = dp(28);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setGravity(Gravity.CENTER);
        page.setPadding(pad, pad, pad, pad);
        label(page, title, 26);
        label(page, text, 17);
        root.addView(page);
        return page;
    }

    private void label(LinearLayout page, String text, int size) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(size);
        view.setTextColor(getColor(R.color.ink));
        view.setGravity(Gravity.CENTER);
        view.setPadding(0, 0, 0, dp(14));
        page.addView(view);
    }

    private EditText field(LinearLayout page, String hint, int type) {
        EditText view = new EditText(this);
        view.setHint(hint);
        view.setInputType(type);
        page.addView(view, new LinearLayout.LayoutParams(-1, -2));
        return view;
    }

    private Button button(LinearLayout page, String text, View.OnClickListener action) {
        Button view = new Button(this);
        view.setText(text);
        view.setOnClickListener(action);
        page.addView(view, new LinearLayout.LayoutParams(-1, -2));
        return view;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    @Override
    public void onBackPressed() {
        if (fullscreen != null) closeFullscreen();
        else if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (web != null) web.onPause();
        CookieManager.getInstance().flush(); // or the family code is forgotten when the app is closed right after
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.onResume();
    }

    @Override
    protected void onDestroy() {
        clear();
        super.onDestroy();
    }
}
