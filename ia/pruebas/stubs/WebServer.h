#pragma once
#include "Arduino.h"
enum {HTTP_GET, HTTP_POST};
struct WebServer{ WebServer(int){} void on(const char*,int,void(*)()){} void begin(){} void handleClient(){} void send(int,const char*,const String&){} void send(int,const char*,const char*){} };
