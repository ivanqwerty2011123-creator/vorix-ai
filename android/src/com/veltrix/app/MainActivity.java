package com.veltrix.app;
import android.app.Activity;
import android.os.Bundle;
import android.content.Intent;
import android.content.ActivityNotFoundException;
import android.net.Uri;
import android.graphics.Color;
import android.graphics.Typeface;
import android.view.Gravity;
import android.view.View;
import android.widget.*;
import android.graphics.drawable.GradientDrawable;

public final class MainActivity extends Activity {
    private static final String SITE = "https://vorix-ai.onrender.com/";
    private TextView status;
    private int dp(int value){ return Math.round(value * getResources().getDisplayMetrics().density); }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(Color.rgb(8,9,10));
        getWindow().setNavigationBarColor(Color.rgb(8,9,10));
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.CENTER);
        root.setPadding(dp(24),dp(40),dp(24),dp(40));
        root.setBackgroundColor(Color.rgb(8,9,10));
        ImageView logo = new ImageView(this);
        logo.setImageResource(R.drawable.veltrix_icon);
        logo.setContentDescription("VELTRIX");
        root.addView(logo, new LinearLayout.LayoutParams(dp(124),dp(124)));
        TextView title = new TextView(this);
        title.setText("VELTRIX");
        title.setTextColor(Color.WHITE);
        title.setTextSize(32);
        title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        title.setGravity(Gravity.CENTER);
        root.addView(title);
        status = new TextView(this);
        status.setText("Открыть рабочее пространство");
        status.setTextColor(Color.rgb(190,195,186));
        status.setTextSize(15);
        status.setGravity(Gravity.CENTER);
        status.setPadding(0,dp(14),0,dp(24));
        root.addView(status);
        Button button = new Button(this);
        button.setText("Открыть VELTRIX");
        button.setAllCaps(false);
        button.setTextColor(Color.rgb(20,25,12));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Color.rgb(168,245,0));
        bg.setCornerRadius(dp(12));
        button.setBackground(bg);
        root.addView(button,new LinearLayout.LayoutParams(dp(254),dp(52)));
        button.setOnClickListener(v -> openSite());
        TextView foot = new TextView(this);
        foot.setText("Онлайн-версия · требуется интернет");
        foot.setTextSize(12);
        foot.setTextColor(Color.rgb(145,150,144));
        foot.setGravity(Gravity.CENTER);
        foot.setPadding(0,dp(18),0,0);
        root.addView(foot);
        setContentView(root);
        if(state==null) root.post(() -> openSite());
    }
    private void openSite(){
        Intent intent=new Intent(Intent.ACTION_VIEW,Uri.parse(SITE));
        intent.addCategory(Intent.CATEGORY_BROWSABLE);
        Bundle extras=new Bundle();
        extras.putBinder("android.support.customtabs.extra.SESSION",null);
        extras.putInt("android.support.customtabs.extra.TOOLBAR_COLOR",Color.rgb(16,17,16));
        extras.putInt("android.support.customtabs.extra.TITLE_VISIBILITY",1);
        intent.putExtras(extras);
        try {startActivity(intent);}
        catch(ActivityNotFoundException ex){status.setText("Установите браузер с поддержкой HTTPS.");}
    }
}
