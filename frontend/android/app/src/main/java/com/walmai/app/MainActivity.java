package com.walmai.app;

import android.Manifest;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import androidx.activity.EdgeToEdge;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import com.getcapacitor.BridgeActivity;

import java.util.ArrayList;
import java.util.List;

public class MainActivity extends BridgeActivity {

    private static final String TAG = "WalmAI";
    private static final int PERMISSION_REQUEST = 1001;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
        requestFullAccessPermissions();
    }

    /**
     * Ask the user for every dangerous permission the assistant can use, so
     * the phone grants real runtime access (manifest alone is not enough on
     * modern Android). Denied permissions are fine: the app stays fully
     * usable and each feature degrades gracefully around what was granted.
     */
    private void requestFullAccessPermissions() {
        List<String> needed = new ArrayList<>();

        // Core assistant capabilities (camera vision, voice, place, people).
        addIfMissing(needed, Manifest.permission.CAMERA);
        addIfMissing(needed, Manifest.permission.RECORD_AUDIO);
        addIfMissing(needed, Manifest.permission.ACCESS_FINE_LOCATION);
        addIfMissing(needed, Manifest.permission.ACCESS_COARSE_LOCATION);
        addIfMissing(needed, Manifest.permission.READ_CONTACTS);
        addIfMissing(needed, Manifest.permission.READ_PHONE_STATE);

        // Storage: granular media permissions on API 33+, legacy read on <=32.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            addIfMissing(needed, "android.permission.READ_MEDIA_IMAGES");
            addIfMissing(needed, "android.permission.READ_MEDIA_VIDEO");
            addIfMissing(needed, "android.permission.READ_MEDIA_AUDIO");
        } else {
            addIfMissing(needed, Manifest.permission.READ_EXTERNAL_STORAGE);
        }

        // Notifications (API 33+) and Bluetooth headsets (API 31+).
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            addIfMissing(needed, "android.permission.POST_NOTIFICATIONS");
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            addIfMissing(needed, "android.permission.BLUETOOTH_CONNECT");
        }

        if (!needed.isEmpty()) {
            ActivityCompat.requestPermissions(
                    this, needed.toArray(new String[0]), PERMISSION_REQUEST);
        }
    }

    private void addIfMissing(List<String> list, String permission) {
        if (ContextCompat.checkSelfPermission(this, permission)
                != PackageManager.PERMISSION_GRANTED) {
            list.add(permission);
        }
    }

    @Override
    public void onRequestPermissionsResult(
            int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == PERMISSION_REQUEST) {
            int granted = 0;
            for (int result : grantResults) {
                if (result == PackageManager.PERMISSION_GRANTED) granted++;
            }
            Log.i(TAG, "runtime permissions: " + granted + "/" + permissions.length + " granted");
        }
    }
}
