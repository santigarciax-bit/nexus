package app.nexus.assistant;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.net.http.SslError;
import org.json.JSONObject;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.ConsoleMessage;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * NexAi for Android.
 * Default: the full NexAi app, bundled inside this APK, powered by Google Gemini (free key). No computer needed.
 * Optional: "Connect to my computer" shows your own NexAi (desktop app) over Wi-Fi instead.
 */
public class MainActivity extends Activity {
    private static final int REQ_MIC = 7, REQ_FILE = 8;
    private static final String PREFS = "nexus", KEY_URL = "url";
    private static final String APP_URL = "file:///android_asset/app/index.html";
    private static final String SIGNIN_URL = "https://santigarciax-bit.github.io/nexus/app/signin.html";
    private String pendingToken = null;

    private SharedPreferences prefs;
    private WebView web;
    private PermissionRequest pendingMic;
    private ValueCallback<Uri[]> fileCallback;
    private String trustedHost = "";
    private boolean standalone = true;

    /** Exposed to the bundled app only: lets its Settings page switch to "my computer". */
    public class Bridge {
        @JavascriptInterface
        public void connectComputer() {
            runOnUiThread(new Runnable() { @Override public void run() { showSetup(null, null); } });
        }

        /** Google / Apple sign-in happens in the browser; the browser hands the result back through nexus://signin. */
        @JavascriptInterface
        public void signIn(String provider) {
            final String p = provider == null ? "google" : provider.replaceAll("[^a-z]", "");
            runOnUiThread(new Runnable() { @Override public void run() {
                try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(SIGNIN_URL + "?provider=" + p + "&return=nexus"))); } catch (Exception ignored) {}
            } });
        }
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        getWindow().setStatusBarColor(Color.parseColor("#080b11"));
        getWindow().setNavigationBarColor(Color.parseColor("#080b11"));
        route(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        route(intent);
    }

    /** nexus://connect?url=... (from a QR code or link) only pre-fills the setup screen; the user still taps Connect. */
    private void route(Intent intent) {
        Uri d = intent == null ? null : intent.getData();
        if (d != null && "nexus".equals(d.getScheme()) && "connect".equals(d.getHost())) {
            showSetup(d.getQueryParameter("url"), null);
            return;
        }
        if (d != null && "nexus".equals(d.getScheme()) && "signin".equals(d.getHost())) {
            pendingToken = d.getQueryParameter("token");
            if (web == null || !standalone) { prefs.edit().remove(KEY_URL).apply(); showStandalone(); } else deliverToken();
            return;
        }
        String url = prefs.getString(KEY_URL, "");
        if (url.isEmpty()) showStandalone(); else showRemote(url);
    }

    // ---------- the bundled app ----------
    private void showStandalone() {
        standalone = true;
        trustedHost = "";
        buildWeb();
        web.addJavascriptInterface(new Bridge(), "NexusApp");
        setContentView(web);
        web.loadUrl(APP_URL);
    }

    // ---------- the user's own computer ----------
    private void showRemote(final String url) {
        standalone = false;
        Uri u = Uri.parse(url);
        trustedHost = u.getHost() == null ? "" : u.getHost();
        buildWeb();
        setContentView(web);
        web.loadUrl(url);
    }

    private void deliverToken() {
        if (pendingToken == null || web == null) return;
        String t = pendingToken;
        pendingToken = null;
        web.evaluateJavascript("if(window.b44TokenSignIn)b44TokenSignIn(" + JSONObject.quote(t) + ")", null);
    }

    private void buildWeb() {
        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#080b11"));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView v, String url) { deliverToken(); }

            @Override
            public void onReceivedSslError(WebView v, SslErrorHandler handler, SslError error) {
                // NexAi on your computer makes its own certificate. Accept it only for the computer the user entered.
                String host = Uri.parse(error.getUrl()).getHost();
                if (!standalone && host != null && host.equals(trustedHost)) handler.proceed(); else handler.cancel();
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (!standalone && r.isForMainFrame()) {
                    showSetup(prefs.getString(KEY_URL, ""), "Couldn't reach NexAi. Is it running on your computer, with phone access on, on the same Wi-Fi?");
                }
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if ("file".equals(u.getScheme())) return false;
                String h = u.getHost();
                if (!standalone && h != null && h.equals(trustedHost)) return false;
                try { startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (Exception ignored) {}
                return true;
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(final PermissionRequest request) {
                runOnUiThread(new Runnable() {
                    @Override public void run() {
                        if (Build.VERSION.SDK_INT >= 23 && checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                            pendingMic = request;
                            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_MIC);
                        } else {
                            request.grant(request.getResources());
                        }
                    }
                });
            }

            // Lets the app's 📎 button pick a photo.
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = cb;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("image/*");
                i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                try { startActivityForResult(Intent.createChooser(i, "Choose a photo"), REQ_FILE); }
                catch (Exception e) { fileCallback = null; return false; }
                return true;
            }

            @Override
            public boolean onConsoleMessage(ConsoleMessage m) {
                Log.i("NexusWeb", m.message());
                return true;
            }
        });
    }

    // ---------- "connect to my computer" screen ----------
    private void showSetup(String prefill, String error) {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#080b11"));
        root.setPadding(dp(24), dp(48), dp(24), dp(24));
        root.setGravity(Gravity.CENTER_HORIZONTAL);

        root.addView(text("N E X A I", 22, "#2ee6c8", true, 0));
        root.addView(text("Connect to NexAi on your computer", 18, "#eaf0f3", false, dp(24)));
        root.addView(text("On your computer open NexAi → Tutorial → turn on phone access, then copy the private link shown there and paste it below. Your phone and computer must be on the same Wi-Fi.", 14, "#8a96a6", false, dp(12)));

        final EditText input = new EditText(this);
        input.setHint("https://192.168.1.20:8766/?key=…");
        input.setHintTextColor(Color.parseColor("#55606e"));
        input.setTextColor(Color.parseColor("#eaf0f3"));
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setSingleLine(false);
        input.setText(prefill == null ? "" : prefill);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(20);
        root.addView(input, lp);

        if (error != null) root.addView(text(error, 13, "#ef4444", false, dp(10)));

        Button go = new Button(this);
        go.setText("Connect");
        go.setAllCaps(false);
        go.setBackgroundColor(Color.parseColor("#2ee6c8"));
        go.setTextColor(Color.parseColor("#07090f"));
        go.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                String u = input.getText().toString().trim();
                if (!u.startsWith("http")) u = "https://" + u;
                Uri uri = Uri.parse(u);
                if (uri.getHost() == null || uri.getHost().isEmpty()) {
                    showSetup(u, "That doesn't look like a NexAi link.");
                    return;
                }
                prefs.edit().putString(KEY_URL, u).apply();
                showRemote(u);
            }
        });
        LinearLayout.LayoutParams glp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(52));
        glp.topMargin = dp(18);
        root.addView(go, glp);

        Button back = new Button(this);
        back.setText("Use NexAi on this phone instead");
        back.setAllCaps(false);
        back.setBackgroundColor(Color.parseColor("#1b2230"));
        back.setTextColor(Color.parseColor("#eaf0f3"));
        back.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                prefs.edit().remove(KEY_URL).apply();
                showStandalone();
            }
        });
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(48));
        blp.topMargin = dp(12);
        root.addView(back, blp);
        setContentView(root);
    }

    private TextView text(String s, int sp, String color, boolean bold, int topPx) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(Color.parseColor(color));
        if (bold) t.setTypeface(android.graphics.Typeface.MONOSPACE, android.graphics.Typeface.BOLD);
        t.setGravity(Gravity.CENTER_HORIZONTAL);
        t.setPadding(0, topPx, 0, 0);
        return t;
    }

    private int dp(int v) { return (int) (v * getResources().getDisplayMetrics().density); }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        if (code == REQ_MIC && pendingMic != null) {
            if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) pendingMic.grant(pendingMic.getResources());
            else pendingMic.deny();
            pendingMic = null;
        }
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        if (code == REQ_FILE && fileCallback != null) {
            Uri[] uris = null;
            if (result == RESULT_OK && data != null) {
                if (data.getClipData() != null) {
                    int n = data.getClipData().getItemCount();
                    uris = new Uri[n];
                    for (int i = 0; i < n; i++) uris[i] = data.getClipData().getItemAt(i).getUri();
                } else if (data.getData() != null) {
                    uris = new Uri[]{data.getData()};
                }
            }
            fileCallback.onReceiveValue(uris);
            fileCallback = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack(); else super.onBackPressed();
    }
}
