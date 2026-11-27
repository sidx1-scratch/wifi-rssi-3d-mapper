plugins { id("com.android.application"); id("org.jetbrains.kotlin.android") }

android { namespace = "com.sidx1.wifirssi"; compileSdk = 35
    defaultConfig { applicationId = "com.sidx1.wifirssi"; minSdk = 24; targetSdk = 35; versionCode = 1; versionName = "1.0" }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
}

kotlin { jvmToolchain(17) }

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("com.google.ar:core:1.45.0")
}
