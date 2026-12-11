#pragma once
#include <stdint.h>

// LCD palsu yang merekam isi baris supaya bisa diperiksa di test.
extern char mock_lcd_row[2][17];

class LiquidCrystal_I2C {
 public:
  LiquidCrystal_I2C(uint8_t address, uint8_t cols, uint8_t rows);
  void init();
  void backlight();
  void setCursor(uint8_t col, uint8_t row);
  void print(const char *text);

 private:
  uint8_t m_cols;
  uint8_t m_rows;
};
