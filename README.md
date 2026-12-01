<img width="1024" height="1024" alt="logo_bordeaux_crema_trasparente" src="https://github.com/user-attachments/assets/b7fd40bf-be6b-4da4-b621-0e9bf794a2aa" />



# AGGRO-Radio-Preliminary-Release-beta1 no fully functional

# 🧬 ⚓ AGGRO RADIO — Audio Control Center Avanzato per PipeWire e Trasmissioni Radio

**Aggro Radio** è un pannello di controllo grafico (GUI) in Python/Tkinter progettato per configurare, blindare e gestire in tempo reale il motore audio **PipeWire** su sistemi Linux (ottimizzato per **Kubuntu 26.04 LTS**), con particolare attenzione alla riproduzione **PCM Bit-Perfect**, all'elaborazione **SoX Resampler (SoXr)** ad altissima precisione e al routing professionale per **dirette radiofoniche e catene DSP**.

---

## ✨ Funzionalità Principali

### 1. 🎛️ SPA, Resample & Bit-Perfect
* **Motore di Ricampionamento Selezionabile**: scelta immediata tra **SoX Resampler (`soxr`)** ad altissima precisione matematica/spettrale e il motore nativo leggero **SPA (`speex`)**, con livello di qualità regolabile (`resample.quality` da 5 a 14).
* **Bypass e Minimo Intervento**: controllo granulare di `spa.resample.disable`, `spa.channelmix.disable`, `spa.channelmix.upmix` e `stream.dont-remix` per preservare la topologia originale dei canali senza alterazioni spaziali.
* **Esclusione Soft Mixer ALSA**: disattivazione del mixer software (`api.alsa.soft-mixer = false`) per inviare il flusso PCM direttamente al DAC hardware senza troncamenti di bit.

### 2. ⏱️ Clock & Famiglie di Frequenze (PLL 44.1 / 48 kHz)
* Gestione separata delle due famiglie di oscillatori al quarzo del DAC:
  * **Quarzo PLL 1 (Base 44.1 kHz)**: `44100 Hz`, `88200 Hz`, `176400 Hz`, `352800 Hz (DXD)`.
  * **Quarzo PLL 2 (Base 48.0 kHz)**: `48000 Hz`, `96000 Hz`, `192000 Hz`, `384000 Hz`.
* Commutazione dinamica tramite `default.clock.allowed-rates` e `default.clock.auto-rate`.

### 3. 📦 Clock Quantum, Buffering & Real-Time
* Personalizzazione diretta dei parametri `default.clock.quantum`, `min-quantum`, `max-quantum` e `quantum-limit` per bilanciare latenza minima e assenza di *xruns*.
* Configurazione automatica del modulo **`libpipewire-module-rtkit`** (`nice.level = -15`, `rt.prio = 85`) per garantire la massima priorità al thread audio in tempo reale.

### 4. 🎯 Gestione Dinamica del Dither
* Regole `stream.rules` dedicate per profondità di bit (**16-bit**, **24-bit**, **32/64-bit**) con selezione dell'algoritmo `dither.method` (`none`, `rectangular`, `triangular`, `triangular-hf`, `wannamaker3`, `shaped5`).

### 5. ⚓ AGGRO: Virtual Sink & Master Clock
* Attivazione e disattivazione rapida con un clic del sink virtuale dedicato **`AGGRO.VirtualSink`** (`10-virtual-sink.conf` / `10-virtual-sink.disable`) basato su `support.null-audio-sink` con `node.passive = false`.
* **Selettore Master Clock (`priority.driver`)**:
  * **Virtual Sink Master (`priority.driver = 2000`)**: mantiene il grafo DSP attivo e stabile anche in assenza di scheda audio hardware.
  * **Scheda Audio Interna Master (`priority.driver = 100`)**: cede il controllo del clock all'hardware principale.

### 6. 📻 Suite "Radio & Catena" & Monitoraggio Live
* **Profili Radio Salvati (`radio_profiles.json`)**: memorizza periferiche (`sources`, `sinks`, `ports`), slot programmi e collegamenti del grafo PipeWire.
* **Avvio Sequenziale con Auto-Sgancio**: lancia applicazioni audio (es. **Carla**, **butt**) una alla volta, attende l'assestamento dei loro nodi su PipeWire e scollega automaticamente i link indesiderati (`pw-link -d`) lasciando l'utente libero di cablare la propria catena.
* **Collegamento a Cascata & Backup Link**: cablaggio rapido *Sorgente → Stadio DSP → Uscita* e salvataggio/ripristino completo di tutti i collegamenti del profilo.
* **Terminale `pw-top` Integrato**: monitoraggio in tempo reale di latenze, quantum, formati ed errori direttamente all'interno dell'interfaccia tramite `xterm`.

### 7. 📖 Guida Tecnica Contestuale & Sicurezza
* **Riquadro Dettaglio Tecnico**: cliccando su qualsiasi parametro viene mostrata una spiegazione approfondita sul funzionamento interno di PipeWire/SPA.
* **Backup & Ripristino**: creazione automatica del file di backup (`.bak`) e riavvio immediato dei demoni `pipewire`, `pipewire-pulse` e `wireplumber`.

---

## 🛠️ Requisiti di Sistema

* **Sistema Operativo**: Linux con PipeWire & WirePlumber (testato su **Kubuntu 26.04 LTS**)
* **Python**: Python 3.10+ con supporto **Tkinter** (`python3-tk`)
* **Utility PipeWire**: `pw-dump`, `pw-link`, `pw-top` (pacchetto `pipewire-bin`)
* **Terminale integrato (opzionale)**: `xterm` (per il monitoraggio `pw-top` nella scheda *Radio & Catena*)

```bash
sudo apt update
sudo apt install python3-tk pipewire-bin xterm
```

---

## 🚀 Avvio Rapido

1. Clona il repository o scarica lo script principale nella tua cartella locale.
2. Avvia l'applicazione con Python 3:

```bash
python3 aggro_fortezza.py
```

Al primo avvio, **Aggro Fortezza** crea automaticamente la directory `~/.config/pipewire/pipewire.conf.d/` e genera i file di configurazione iniziali e di backup.

---

## 📂 File Gestiti dall'Applicazione

| Percorso | Descrizione |
| :--- | :--- |
| `~/.config/pipewire/pipewire.conf.d/99-aggro-fortezza.conf` | Configurazione principale PipeWire (SoXr, clock, quantum, dither, RTKit) |
| `~/.config/pipewire/pipewire.conf.d/99-aggro-fortezza.conf.bak` | Copia di backup automatico per il ripristino rapido |
| `~/.config/pipewire/pipewire.conf.d/10-virtual-sink.conf` | Definizione del nodo `AGGRO.VirtualSink` (rinominato in `.disable` quando spento) |
| `~/.config/pipewire/radio_profiles.json` | Archivio JSON dei profili Radio, slot programmi e connessioni salvate |

---

## 📄 Licenza

Progetto sviluppato per la gestione avanzata e audiophile di PipeWire su Linux. Liberamente personalizzabile ed estendibile.
