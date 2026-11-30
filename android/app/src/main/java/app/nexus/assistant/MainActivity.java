package app.nexus.assistant;

import android.Manifest;
import android.app.Activity;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.SslErrorHandler;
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
 * Nexus for Android: a thin app around the Nexus web app that runs on your own computer.
 * Enter the private link from Nexus (Tutorial page) once; the app remembers it.
 */
public class MainActivity extends Activity {
    private static final int REQ_MIC = 7;
    private static final String PREFS = "nexus";
    private static final String KEY_URL = "url";

    private SharedPreferences prefs;
    private WebView web;
    private PermissionRequest pendingMic;
    private String trustedHost = "";

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        getWindow().setStatusBarColor(Color.parseColor("#080b11"));
        getWindow().setNavigationBarColor(Color.parseColor("#080b11"));
        String url = prefs.getString(KEY_URL, "");
        if (url.isEmpty()) showSetup(null); else showWeb(url);
    }

    // ---------- first-run / change-server screen ----------
    private void showSetup(String error) {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#080b11"));
        root.setPadding(dp(24), dp(48), dp(24), dp(24));
        root.setGravity(Gravity.CENTER_HORIZONTAL);

        TextView title = text("N E X U S", 22, "#2ee6c8", true);
        root.addView(title);
        root.addView(text("Connect to Nexus on your computer", 18, "#eaf0f3", false, dp(24)));
        root.addView(text("On your computer open Nexus → Tutorial → turn on phone access, then copy the private link shown there and paste it below. Your phone and computer must be on the same Wi-Fi.", 14, "#8a96a6", false, dp(12)));

        final EditText input = new EditText(this);
        input.setHint("https://192.168.1.20:8766/?key=…");
        input.setHintTextColor(Color.parseColor("#55606e"));
        input.setTextColor(Color.parseColor("#eaf0f3"));
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setSingleLine(false);
        input.setText(prefs.getString(KEY_URL, ""));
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
                    showSetup("That doesn't look like a Nexus link.");
                    return;
                }
                prefs.edit().putString(KEY_URL, u).apply();
                showWeb(u);
            }
        });
        LinearLayout.LayoutParams glp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(52));
        glp.topMargin = dp(18);
        root.addView(go, glp);
        setContentView(root);
    }

    private TextView text(String s, int sp, String color, boolean bold) { return text(s, sp, color, bold, dp(0)); }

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

    // ---------- the Nexus web app ----------
    private void showWeb(final String url) {
        trustedHost = Uri.parse(url).getHost();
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
            public void onReceivedSslError(WebView v, SslErrorHandler handler, SslError error) {
                // Nexus makes its own certificate. Accept it only for the computer the user entered.
                String host = Uri.parse(error.getUrl()).getHost();
                if (host != null && host.equals(trustedHost)) handler.proceed(); else handler.cancel();
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) {
                    showSetup("Couldn't reach Nexus. Is it running on your computer, with phone access on, on the same Wi-Fi?");
                }
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                String h = r.getUrl().getHost();
                if (h != null && h.equals(trustedHost)) return false;
                try { startActivity(new android.content.Intent(android.content.Intent.ACTION_VIEW, r.getUrl())); } catch (Exception ignored) {}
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
        });

        setContentView(web);
        web.loadUrl(url);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        if (code == REQ_MIC && pendingMic != null) {
            if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) pendingMic.grant(pendingMic.getResources());
            else pendingMic.deny();
            pendingMic = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack(); else super.onBackPressed();
    }
}
