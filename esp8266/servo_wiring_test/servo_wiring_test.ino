/*
 * Servo wiring test ONLY — no WiFi, no MQTT.
 * Flash this first to verify power + signal before vision_servo.ino.
 *
 * CORRECT WIRING (3-wire servo):
 *   RED    -> 5V external supply (+)   [NOT 3.3V, NOT signal pin]
 *   BROWN  -> ESP GND (and supply GND)
 *   ORANGE -> D5 (GPIO14)              [signal — never to GND or VIN]
 *
 * Some servos label ground YELLOW and signal ORANGE — check your datasheet.
 * Only ONE wire goes to D5; the ground wire goes to G.
 */
#include <Servo.h>

Servo myServo;
const int servoPin = 14;  // D5 on NodeMCU

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n=== SERVO WIRING TEST ===");
  Serial.println("Pin D5 (GPIO14). Servo should sweep 0-180-90 on boot.");
  myServo.attach(servoPin, 600, 2400);
  myServo.write(0);
  delay(1000);
  myServo.write(180);
  delay(1000);
  myServo.write(90);
  Serial.println("Boot sweep done. Looping 45 <-> 135 every 2s...");
}

void loop() {
  myServo.write(45);
  Serial.println("45 deg");
  delay(2000);
  myServo.write(135);
  Serial.println("135 deg");
  delay(2000);
}
