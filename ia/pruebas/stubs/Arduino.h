#pragma once
#include <cstdint>
#include <cstdio>
#include <string>
#include <cmath>
typedef uint8_t byte;
#define OUTPUT 1
#define LOW 0
#define HIGH 1
inline unsigned long millis(){return 0;} inline unsigned long micros(){return 0;} inline void delay(unsigned long){}
inline void pinMode(int,int){} inline void digitalWrite(int,int){}
struct String{ std::string s; String(const char*c=""):s(c){} String(int v){s=std::to_string(v);} String(unsigned v){s=std::to_string(v);} String(unsigned long v){s=std::to_string(v);} String(float v,int){s=std::to_string(v);}
 String operator+(const String&o)const{String r;r.s=s+o.s;return r;} String operator+(const char*o)const{String r;r.s=s+o;return r;} const char* c_str()const{return s.c_str();} };
inline String operator+(const char*a,const String&b){String r;r.s=std::string(a)+b.s;return r;}
struct SerialT{ void begin(int){} template<class...A> void printf(const char*,A...){} void println(const char*){} } ;
static SerialT Serial;
