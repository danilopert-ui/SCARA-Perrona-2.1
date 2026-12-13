#pragma once
#include "Arduino.h"
struct IP{ String toString(){return String("192.168.4.1");} };
struct WiFiT{ bool softAP(const char*,const char*,int,int,int){return true;} IP softAPIP(){return IP();} }; static WiFiT WiFi;
