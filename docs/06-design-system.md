# 6. Stitch Design-System Direction

**Stitch Project:** `CSP Emergency Response Platform` (`projects/15819102630629909400`)  
**Stitch Design System:** `CSP Clinical Emergency Design System` (`assets/2239115943179235114`)  
**Status:** Design tokens and direction established in Stitch; individual screens intentionally deferred until architecture & API contract approval.

---

## 6.1 Visual Identity & Principles

The platform is designed as a **high-trust clinical emergency-response and dispatch system**, prioritizing instant situational awareness over decorative chrome:

1. **Unambiguous Semantic Urgency**: Red is strictly reserved for active emergencies (`ALERT_RECEIVED`, `SOS`, `CRITICAL`). Calm clinical navy (`#0F4C81`) anchors primary navigation and non-emergency actions.
2. **High-Contrast Daylight Legibility**: Light mode (`#F8FAFC` / `#FFFFFF` surfaces with `#0F172A` text) ensures readability outdoors on mobile PWAs and under bright hospital lighting.
3. **Tabular Telemetry & Scannability**: Vitals, GPS coordinates, countdown timers, and case codes (`CSP-2026-0001`) use `IBM Plex Sans` / monospace tabular numerals so numbers never jitter during live updates.
4. **Explicit Simulation Labelling**: Simulated vitals (`vitals_is_simulated = true`) and seeded hospitals/ambulances (`is_simulated = true`) always render a subtle `SIMULATED` pill badge so demo data is never mistaken for live clinical availability.

## 6.2 Core Design Tokens (Tailwind CSS Mapping)

| Token Category | Token Name | Hex / Value | Usage |
| :--- | :--- | :--- | :--- |
| **Brand Primary** | `clinical-navy` | `#0F4C81` | Primary buttons, active nav, hospital headers |
| **Normal / Safe** | `status-normal` | `#059669` (bg `#D1FAE5`) | `AVAILABLE`, `SAFE`, `ARRIVED`, `CLOSED` |
| **Warning / Active** | `status-warning` | `#D97706` (bg `#FEF3C7`) | `HOSPITAL_NOTIFIED`, `EN_ROUTE`, 60s escalation countdown |
| **Critical / SOS** | `status-critical` | `#DC2626` (bg `#FEE2E2`) | `ALERT_RECEIVED`, `MANUAL_SOS`, impact trigger |
| **Neutral Surface** | `surface-base` / `card` | `#F8FAFC` / `#FFFFFF` | Page canvas and elevated clinical cards |
| **Typography** | `font-display` | `Plus Jakarta Sans` | Screen titles, case headers, ETA callouts |
| **Typography** | `font-sans` | `Inter` | Body copy, forms, clinical notes |
| **Typography** | `font-mono` | `IBM Plex Sans` / `JetBrains Mono` | Case IDs, coordinates, vitals, timestamps |
| **Shape** | `rounded-card` | `8px` (`ROUND_EIGHT`) | Cards, inputs, alert banners, map containers |

## 6.3 Cross-Role Shared Architecture

All three interfaces consume the same `frontend/src/shared/design/` primitives (`StatusBadge`, `CaseTimeline`, `VitalsCard`, `EmergencyMap`, `SimulatedBadge`) while adapting layout density to the user's physical context:

| Interface | Form Factor | Layout & Interaction Focus |
| :--- | :--- | :--- |
| **B. Patient & Family PWA** | Mobile-first (`375px–430px`) | Large, deliberate **SOS** action (with confirmation/cancel guard), single-card live case status, Leaflet ambulance tracker, emergency contacts, and transparent expense breakdown. |
| **C. Hospital Dashboard** | Desktop command (`1280px+`) | Split-pane triage queue (left) + live map & patient clinical card (right). Prominent 60-second response countdown bar, one-click **Accept / Decline**, and structured treatment/expense entry. |
| **D. Driver PWA** | Mobile-first, high-contrast | Minimal-distraction, large touch targets (`>= 48px`) for **Start En Route / Arrived / At Hospital**, full-bleed OSRM route map, and automatic GPS telemetry indicator. |
