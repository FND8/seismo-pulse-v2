#include <Arduino.h>
#include <LiquidCrystal_I2C.h>

#include <string.h>

char mock_lcd_row[2][17] = {"", ""};

static uint32_t s_now_ms = 0;
static uint8_t s_pin[40];
static uint32_t s_duty[8];
static uint8_t s_lcd_col = 0;
static uint8_t s_lcd_row = 0;

void mock_reset() {
  s_now_ms = 0;
  memset(s_pin, 0, sizeof(s_pin));
  memset(s_duty, 0, sizeof(s_duty));
  s_lcd_col = 0;
  s_lcd_row = 0;
  memset(mock_lcd_row, 0, sizeof(mock_lcd_row));
}

void mock_advance(uint32_t ms) { s_now_ms += ms; }
uint8_t mock_pin(uint8_t pin) { return pin < 40 ? s_pin[pin] : 0; }
uint32_t mock_duty(uint8_t channel) { return channel < 8 ? s_duty[channel] : 0; }

uint32_t millis() { return s_now_ms; }
uint32_t micros() { return s_now_ms * 1000UL; }
void delay(uint32_t ms) { s_now_ms += ms; }

void pinMode(uint8_t pin, uint8_t mode) {
  (void)pin;
  (void)mode;
}

void digitalWrite(uint8_t pin, uint8_t value) {
  if (pin < 40) s_pin[pin] = value;
}

int digitalRead(uint8_t pin) { return pin < 40 ? s_pin[pin] : 0; }

void ledcSetup(uint8_t channel, uint32_t freq, uint8_t resolution) {
  (void)freq;
  (void)resolution;
  if (channel < 8) s_duty[channel] = 0;
}

void ledcAttachPin(uint8_t pin, uint8_t channel) {
  (void)pin;
  (void)channel;
}

void ledcWrite(uint8_t channel, uint32_t duty) {
  if (channel < 8) s_duty[channel] = duty;
}

LiquidCrystal_I2C::LiquidCrystal_I2C(uint8_t address, uint8_t cols,
                                     uint8_t rows)
    : m_cols(cols), m_rows(rows) {
  (void)address;
}

void LiquidCrystal_I2C::init() {}
void LiquidCrystal_I2C::backlight() {}

void LiquidCrystal_I2C::setCursor(uint8_t col, uint8_t row) {
  s_lcd_col = col;
  s_lcd_row = row;
}

void LiquidCrystal_I2C::print(const char *text) {
  if (text == nullptr || s_lcd_row >= 2) return;
  uint8_t col = s_lcd_col;
  while (*text && col < 16) {
    mock_lcd_row[s_lcd_row][col] = *text;
    col++;
    text++;
  }
  mock_lcd_row[s_lcd_row][16] = '\0';
  s_lcd_col = col;
}
