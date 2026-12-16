#include "hw_revision_service.h"

#include <Arduino.h>
#include <hardware/adc.h>
#include <hardware/gpio.h>
#include <hw_revision_store.h>
#include "pins.h"

static const uint8_t VSYS_SAMPLES = 8;
static const uint8_t ADC_FIRST_PIN = 26;  // GP26 is ADC0

static HwRevisionStore store(HW_REVISION_FILE_A, HW_REVISION_FILE_B);
static const HwRevisionInfo* current = &HW_REVISION_DETECTED_REV2_OR_3;
static bool stored = false;
static bool vsysDivider = false;
static uint16_t vsysCounts = 0;

/**
 * @brief Average ADC counts on GP29 with the pull-down on, then the pin left as an
 *        analog input without pulls (as the Pico's VSYS sense)
 *
 * analogRead() turns the ADC on and sets the pin up as an analog input, which switches its
 * pulls off; the pull-down is put back for the reading. An unconnected GP29 (rev 2, rev 3) then
 * reads near 0, the Pico's 200k/100k VSYS divider (rev 1.1) about 0.5-1 V.
 */
static uint16_t readVsysSense() {
    analogRead(VSYS_SENSE_PIN);
    gpio_pull_down(VSYS_SENSE_PIN);
    delay(2);  // the pin's capacitance through the ~50 kohm pull-down settles in microseconds
    adc_select_input(VSYS_SENSE_PIN - ADC_FIRST_PIN);
    uint32_t sum = 0;
    for (uint8_t i = 0; i < VSYS_SAMPLES; i++) sum += adc_read();
    gpio_disable_pulls(VSYS_SENSE_PIN);
    return (uint16_t)(sum / VSYS_SAMPLES);
}

void hwRevisionBegin() {
    vsysCounts = readVsysSense();
    vsysDivider = hwVsysDividerPresent(vsysCounts);
    bool repaired = true;
    HwRevisionChoice c = store.load(vsysDivider, repaired);
    current = c.revision;
    stored = c.source != HwRevisionSource::Detected;
    Serial.printf("Hardware: %s (%s; GP29 %u counts)\r\n", current->description,
                  stored ? (c.source == HwRevisionSource::CopyA ? "stored" : "stored, copy B") : "detected",
                  (unsigned)vsysCounts);
    if (!repaired) Serial.println("Hardware revision: a copy could not be rewritten");
}

const char* hwRevisionDescription() { return current->description; }

const char* hwRevisionCode() { return current->code; }

bool hwRevisionStored() { return stored; }

uint16_t hwRevisionVsysCounts() { return vsysCounts; }

bool hwRevisionSet(const char* code) {
    const HwRevisionInfo* rev = hwRevisionFind(code);
    if (rev == nullptr || !store.save(code)) return false;
    current = rev;
    stored = true;
    return true;
}

bool hwRevisionClear() {
    bool ok = store.clear();
    if (ok) {
        current = &hwRevisionDetected(vsysDivider);
        stored = false;
    }
    return ok;
}
