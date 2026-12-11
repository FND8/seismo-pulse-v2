// Mock minimal Arduino untuk menguji logika aktuator di host (bukan firmware).
#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <math.h>

typedef uint8_t byte;

#define HIGH 0x1
#define LOW 0x0
#define INPUT 0x01
#define OUTPUT 0x03
#define INPUT_PULLUP 0x05

void pinMode(uint8_t pin, uint8_t mode);
void digitalWrite(uint8_t pin, uint8_t value);
int digitalRead(uint8_t pin);
void delay(uint32_t ms);
uint32_t millis();
uint32_t micros();

void ledcSetup(uint8_t channel, uint32_t freq, uint8_t resolution);
void ledcAttachPin(uint8_t pin, uint8_t channel);
void ledcWrite(uint8_t channel, uint32_t duty);

// --- kontrol mock ---
void mock_reset();
void mock_advance(uint32_t ms);
uint8_t mock_pin(uint8_t pin);
uint32_t mock_duty(uint8_t channel);
