#pragma once

#define WIFI_SSID "your-network"
#define WIFI_PASSWORD "your-password"

#define SERVER_URL "https://tracetemp.example.com"
#define DEVICE_SERIAL "TT-001"
#define DEVICE_KEY "the key shown when the device was added"

#define BATTERY_PIN 35

// Root certificate of your server, in PEM format.
static const char ROOT_CA[] = R"PEM(
-----BEGIN CERTIFICATE-----
-----END CERTIFICATE-----
)PEM";
