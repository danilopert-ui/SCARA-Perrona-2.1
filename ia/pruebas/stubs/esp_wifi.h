#pragma once
#define ESP_OK 0
struct sta_t{ int rssi; }; struct wifi_sta_list_t{ sta_t sta[10]; int num; };
inline int esp_wifi_ap_get_sta_list(wifi_sta_list_t* l){ l->num=0; return 0; }
