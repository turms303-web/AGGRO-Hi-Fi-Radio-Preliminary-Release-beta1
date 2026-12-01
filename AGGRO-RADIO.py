import json
import os
import re
import subprocess
import time
import tkinter as tk
from tkinter import messagebox, ttk

# Percorsi dei file di configurazione e backup
CONFIG_DIR = os.path.expanduser("~/.config/pipewire/pipewire.conf.d/")
CONFIG_PATH = os.path.join(CONFIG_DIR, "99-aggro-fortezza.conf")
BACKUP_PATH = os.path.join(CONFIG_DIR, "99-aggro-fortezza.conf.bak")

# Percorsi per ⚓ AGGRO: Virtual Sink
VIRTUAL_SINK_ACTIVE_PATH = os.path.join(CONFIG_DIR, "10-virtual-sink.conf")
VIRTUAL_SINK_DISABLED_PATH = os.path.join(CONFIG_DIR, "10-virtual-sink.disable")

# Percorso profili Radio & Catena
PROFILES_PATH = os.path.expanduser("~/.config/pipewire/radio_profiles.json")

DEFAULT_SLOTS = [
    {
        "id": "slot_1",
        "label": "Carla",
        "command": "carla",
        "icon": "🎛️",
        "node_match": "Carla",
        "timeout": 25,
    },
    {
        "id": "slot_2",
        "label": "butt",
        "command": "butt",
        "icon": "🎙️",
        "node_match": "butt",
        "timeout": 20,
    },
]

radio_state = {
    "active_profile": "Diretta Radio",
    "profiles": {
        "Diretta Radio": {
            "devices": {"sources": [], "sinks": [], "ports": []},
            "slots": [dict(s) for s in DEFAULT_SLOTS],
            "links": [],
        }
    },
    "running_procs": {},
    "photo_refs": [],
}

xterm_proc = None
xterm_after_id = None


def genera_contenuto_virtual_sink(priority_driver="2000"):
    return f"""context.objects = [
    {{
        factory = adapter
        args = {{
            factory.name           = support.null-audio-sink
            node.name              = "AGGRO.VirtualSink"
            node.description       = "⚓ AGGRO: Virtual Sink"
            media.class            = "Audio/Sink"
            audio.position         = [ FL FR ]

            # 1. SENZA SCHEDA AUDIO: il Virtual Sink DEVE essere il clock master attivo
            priority.driver        = {priority_driver}
            node.passive           = false

            # 2. Mantiene il DSP attivo e stabile anche in assenza di hardware
            adapter.auto-port-config = {{
                mode     = dsp
                monitor  = true
                control  = false
                position = preserve
            }}

            node.props = {{
                media.class            = "Audio/Sink"
                object.role            = "output"
                accessibility.can-mute = true
                resample.disable       = false
            }}
        }}
    }}
]
"""


# Dizionario dei dettagli tecnici integrale con descrizioni esaustive originali
DETTAGLI_TECNICI = {
    "soxr": (
        "• Motore SoX Resampler (soxr):\n"
        "Implementazione software di riferimento assoluto basata sul motore libsoxr, progettata per gestire la conversione "
        "delle frequenze di campionamento PCM con un rigore matematico e spettrale di grado professionale. "
        "Capacità di calcolo: opera nativamente con elaborazione in virgola mobile a 32-bit (float) o 64-bit (double precision), "
        "sfruttando le estensioni vettoriali dell'instruction set della CPU (come SSE, AVX o Neon) per massimizzare il parallelismo "
        "aritmetico durante la convoluzione dei campioni. "
        "Filtri di aliasing e Taps: utilizza banchi di filtri FIR (Finite Impulse Response) polifase ad altissima densità, "
        "configurabili dinamicamente con decine di migliaia di taps (coefficienti di filtro, tipicamente scalati in base al "
        "fattore di conversione e al livello di qualità SPA 14). Questo garantisce una pendenza di transizione abrupt e "
        "una reiezione della banda di arresto (stopband attenuation) superiore a 150-180 dB, azzerando totalmente sia "
        "l'aliasing foldover sia la distorsione di intermodulazione (IMD). "
        "Dove, quando e perché: interviene attivamente nel server audio PipeWire ogni qualvolta un flusso multimediale "
        "possiede una frequenza di campionamento (es. 44.1 kHz da file CD o streaming) non coincidente con il clock "
        "master impostato sul server o sulla periferica hardware (es. 48 kHz o multipli), oppure quando il motore di "
        "auto-rate non può effettuare il bypass diretto. Il perché risiede nella necessità di preservare la risposta "
        "in frequenza lineare e la coerenza di fase intercanale, prevenendo il transient smearing tipico dei resampler "
        "di qualità inferiore e garantendo una trasparenza timbrica assoluta anche sotto carichi di calcolo gravosi."
    ),
    "speex": (
        "• Motore Base SPA (speex):\n"
        "Implementazione di ricampionamento nativa e leggera integrata nel framework SPA (Simple Plugin API) di PipeWire, "
        "originariamente derivata dalle librerie di elaborazione audio Speex e ottimizzata per la massima efficienza computazionale. "
        "Capacità di calcolo: progettata con un footprint di calcolo estremamente ridotto, richiede un numero di cicli di clock della CPU "
        "notevolmente inferiore rispetto a SoX Resampler. Esegue calcoli in virgola mobile o fissa a 32-bit leggeri, evitando vettorizzazioni "
        "complesse e riducendo al minimo l'impatto sul thread audio in tempo reale. "
        "Filtri di aliasing e Taps: utilizza banchi di filtri a basso numero di taps (coefficienti ridotti) e algoritmi di interpolazione "
        "semplificati. Questo comporta una reiezione della banda di arresto (stopband attenuation) limitata (generalmente nell'ordine dei 60-80 dB) "
        "e una pendenza di transizione meno ripida, introducendo potenzialmente lievi residui di aliasing spettrale, un limitato roll-off "
        "alle altissime frequenze e una minore precisione di fase rispetto a soluzioni di grado audiophile. "
        "Dove, quando e perché: interviene come opzione di default o quando viene esplicitamente selezionato nel file di configurazione per "
        "garantire massima compatibilità. Viene impiegato tipicamente su hardware datato, sistemi embedded o macchine con forti limitazioni "
        "di risorse di calcolo (CPU throttling), dove la priorità assoluta è la stabilità del sistema operativo, la prevenzione dei dropouts "
        "e il mantenimento di una latenza ridotta a scapito della trasparenza spettrale assoluta."
    ),
    "soft-mixer": (
        "• Disabilitazione Soft Mixer ALSA (api.alsa.soft-mixer & spa.api.alsa.soft-mixer):\n"
        "Parametro strutturale per la disattivazione totale del mixer software integrato nel plugin ALSA e nella Simple Plugin API di PipeWire. "
        "Capacità di calcolo e meccanismo: inibisce l'applicazione di attenuazioni o guadagni aritmetici intermedi gestiti via software "
        "sul dispositivo audio, forzando l'interfacciamento diretto (hardware direct mapping) con i driver del kernel Linux. "
        "Integrità del segnale: evitando l'intervento del soft-mixer, si impedisce il troncamento dei bit e la degradazione della gamma "
        "dinamica, garantendo il transito bit-perfect puro verso il convertitore digitale-analogico (DAC)."
    ),
    "spa.resample.disable": (
        "• Bypass del Resampler (spa.resample.disable):\n"
        "Parametro di controllo strutturale per la disattivazione totale del motore di ricampionamento all'interno della "
        "Simple Plugin API (SPA) di PipeWire. "
        "Capacità di calcolo e meccanismo: agisce monitorando in tempo reale la corrispondenza matematica tra la frequenza "
        "di campionamento del flusso sorgente (es. un file audio o un client) e il clock master configurato sulla periferica "
        "hardware o sul server. Se le frequenze coincidono, il server bypassa interamente l'allocazione e l'esecuzione "
        "dei buffer di conversione e dei cicli di convoluzione del DSP, azzerando completamente il carico computazionale "
        "associato al resampling e riducendo al minimo la latenza di attraversamento. "
        "Filtri, aliasing e integrità del segnale: escludendo l'intero stadio di interpolazione, evita l'impiego dei filtri FIR "
        "o IIR e previene qualsiasi forma di manipolazione spettrale, introducendo un errore di filtraggio pari a zero, "
        "assenza totale di distorsione armonica (THD) e conservazione millimetrica della risposta impulsiva originale. "
        "Dove, quando e perché: viene impostato nelle catene di riproduzione audio orientate alla massima fedeltà "
        "ogni volta che la sorgente sonora viene riprodotta alla sua frequenza nativa (es. 44.1 kHz su sink a 44.1 kHz o tramite "
        "la commutazione dinamica dell'auto-rate). Il perché risiede nella necessità fondamentale di garantire il transito "
        "bit-perfect puro, impedendo qualsiasi intervento software superfluo sul flusso PCM quando non è richiesta alcuna "
        "conversione di frequenza."
    ),
    "spa.channelmix.disable": (
        "• Bypass del Mixer Canali (spa.channelmix.disable):\n"
        "Parametro strutturale per la disattivazione integrale della matrice di mixaggio dei canali all'interno della "
        "Simple Plugin API (SPA) di PipeWire. "
        "Capacità di calcolo e meccanismo: interviene bloccando l'allocazione e l'esecuzione del motore di channel mixing, "
        "un sottosistema aritmetico che normalmente elabora matrici di guadagno, sommatorie e routing multicanale (es. downmix "
        "da 5.1 a stereo o upmix stereofonico). Escludendo questo modulo, il server evita qualsiasi moltiplicazione matriciale e "
        "somma ponderata dei canali in virgola mobile, riducendo i cicli di CPU e azzerando gli errori di arrotondamento numerico. "
        "Integrità del segnale e posizionamento: impedisce qualsiasi alterazione o ridistribuzione spaziale dei flussi audio, "
        "forzando un instradamento diretto, simmetrico e inalterato (es. da stereo nativo a stereo diretto). "
        "Dove, quando e perché: viene impiegato nelle configurazioni di ascolto critiche e Hi-Fi per impedire che tracce "
        "stereofoniche pure subiscano manipolazioni di canale, panning o normalizzazioni indesiderate, garantendo "
        "che la separazione dei canali (channel separation) e la geometria del soundstage rimangano rigorosamente fedeli "
        "all'incisione originale."
    ),
    "spa.channelmix.upmix": (
        "• Upmixing Canali Stereo (spa.channelmix.upmix):\n"
        "Parametro di controllo strutturale per l'espansione automatica dei flussi audio stereo su configurazioni "
        "multicanale all'interno della Simple Plugin API (SPA) di PipeWire. "
        "Capacità di calcolo e meccanismo: attiva algoritmi di decodifica matriciale e correlazione di fase "
        "in virgola mobile a 32/64-bit per estrarre e ridistribuire i componenti sonori (come il canale centrale "
        "o i surround) a partire da una sorgente stereo bidimensionale. Questo processo richiede calcoli matriciali "
        "dinamici e l'impiego di filtri di ritardo, sfasamento e cross-feed per la decorrelazione dei canali. "
        "Filtri e integrità spettrale: l'elaborazione introduce reti di filtri allpass e matrici di guadagno che, "
        "sebbene progettate per preservare il bilanciamento energetico complessivo, modificano artificialmente la "
        "correlazione di fase intercanale, introducendo potenziali fenomeni di comb filtering e alterando la focalizzazione "
        "geometrica del fronte sonoro. "
        "Dove, quando e perché: viene disattivato rigorosamente nelle catene di ascolto Hi-Fi e ad alta fedeltà "
        "per impedire l'estensione artificiale o la spazializzazione spuria su canali non previsti dall'incisione nativa, "
        "garantendo che la riproduzione stereofonica rimanga rigorosamente ancorata alla direzionalità e al soundstage "
        "originali voluti dal fonico in fase di mixaggio."
    ),
    "default.clock.allowed-rates": (
        "• Frequenze di Campionamento e Clock (default.clock.allowed-rates):\n"
        "Parametro strutturale per la definizione dell'array delle frequenze di campionamento gestite da PipeWire.\n\n"
        "1. QUARZO / PLL 1 (Base 44.1 kHz):\n"
        "   Sincronizzato sui multipli dell'oscillatore dedicato a 22.5792 MHz (o 45.1584 MHz):\n"
        "   - 44100 Hz (CD Audio)\n"
        "   - 88200 Hz (Hi-Res x2)\n"
        "   - 176400 Hz (Hi-Res x4)\n"
        "   - 352800 Hz / DXD (Hi-Res x8)\n\n"
        "2. QUARZO / PLL 2 (Base 48 kHz):\n"
        "   Sincronizzato sui multipli dell'oscillatore dedicato a 24.576 MHz (o 49.152 MHz):\n"
        "   - 48000 Hz (Video / Studio)\n"
        "   - 96000 Hz (Hi-Res x2)\n"
        "   - 192000 Hz (Hi-Res x4)\n"
        "   - 384000 Hz (Hi-Res x8)\n\n"
        "Il server adatta il clock nativo del DAC all'oscillatore di riferimento corretto "
        "in base alla traccia, evitando conversioni software intermedie e riducendo il jitter temporale."
    ),
    "default.clock.quantum": (
        "• Gestione Buffer e Quantum (default.clock.quantum):\n"
        "Parametro strutturale per il controllo della dimensione dei buffer e della granularità temporale all'interno del server audio PipeWire. "
        "Capacità di calcolo e meccanismo: regola direttamente la dimensione dei blocchi in campioni elaborati per ciclo dal thread audio in tempo reale (RT scheduling) e dai client applicativi. Definisce il period size del flusso PCM: valori ridotti (es. 64, 128 o 256 campioni) comprimono la latenza di attraversamento (round-trip latency) a pochi millisecondi, ma richiedono un'efficienza di calcolo estrema e una stabilità assoluta del kernel e dei driver per evitare interruzioni; valori ampi (es. 1024, 2048 o 8192 campioni) espandono la finestra temporale di elaborazione, offrendo un margine di sicurezza elevatissimo. "
        "Buffering, ring buffer e stabilità temporale: gestisce la capienza dei ring buffer di interconnessione tra i client, il server e i driver hardware sottostanti (es. ALSA). Un dimensionamento adeguato previene categoricamente i fenomeni di buffer underrun e overrun (xruns), stabilizzando la trasmissione dei pacchetti di dati nel dominio temporale e azzerando le micro-interruzioni del flusso sotto carichi di calcolo gravosi o in presenza di elaborazioni concorrenti. "
        "Dove, quando e perché: viene configurato nelle proprietà di timing del server per bilanciare dinamicamente la reattività del sistema e la robustezza della riproduzione. Il perché risiede nella necessità fondamentale di governare con precisione chirurgica la latenza e l'affidabilità del motore audio, adattando la finestra di buffering alle specifiche esigenze operative della catena di ascolto o di lavoro."
    ),
    "resample.quality": (
        "• Qualità del Ricampionamento (resample.quality):\n"
        "Parametro di controllo operativo per la definizione del livello di precisione e della complessità algoritmica "
        "del motore di ricampionamento (soxr o speex) all'interno di PipeWire. "
        "Capacità di calcolo e meccanismo: regola dinamicamente l'intensità di calcolo, il fattore di sovracampionamento (oversampling) "
        "e l'impiego delle risorse della CPU. Impostazioni elevate (es. valore 14 per libsoxr) attivano banchi di filtri complessi "
        "basati su calcoli in virgola mobile a doppia precisione (64-bit double), impegnando intensamente i thread di elaborazione "
        "per la convoluzione vettoriale dei campioni. "
        "Filtri, aliasing e pendenza: determina direttamente il numero di taps (coefficienti) del filtro FIR polifase, garantendo "
        "un'attenuazione della banda di arresto (stopband attenuation) superiore a 150 dB e una transizione estremamente ripida. "
        "Questo elimina completamente l'aliasing spettrale, previene il roll-off sulle alte frequenze e mantiene inalterata la coerenza di fase. "
        "Dove, quando e perché: viene configurato al massimo livello consentito nelle catene di riproduzione audio Hi-Fi ogni volta "
        "che il bypass totale del resampler non è applicabile (es. flussi con frequenze non gestite nativamente dall'hardware). "
        "Il perché risiede nella necessità di minimizzare drasticamente ogni artefatto di conversione, assicurando che il ricampionamento "
        "forzato avvenga con la massima trasparenza spettrale e matematica possibile."
    ),
    "stream.dont-remix": (
        "• Prevenzione del Rimappaggio dei Flussi (stream.dont-remix):\n"
        "Parametro strutturale booleano per l'inibizione delle regole automatiche di rimappaggio e mixaggio dei canali applicate dai gestori di sessione (session manager) sui singoli flussi in PipeWire. "
        "Capacità di calcolo e meccanismo: agisce imponendo al client o al flusso audio di mantenere rigorosamente la propria configurazione di canali nativa (es. stereo 2.0 o multicanale discreto), impedendo al gestore di sessione di applicare matrici di upmixing o downmixing per adattare il flusso al layout predefinito del dispositivo di output. "
        "Integrità del segnale e coerenza spaziale: preserva l'integrità del formato originale evitando conversioni di canale indesiderate e garantendo che i dati audio raggiungano il sink di destinazione esattamente nella forma in cui sono stati emessi dall'applicazione sorgente. "
        "Dove, quando e perché: viene configurato nelle proprietà dei flussi o dei client multimediali orientati alla massima fedeltà per impedire alterazioni spaziali e forzare il rispetto della topologia dei canali d'origine."
    ),
    "dither": (
        "• Gestione Dither (dither.method):\n"
        "Algoritmo di dithering applicato ai flussi audio per prevenire la distorsione di quantizzazione e la correlazione del rumore "
        "durante la riduzione o la manipolazione della profondità di bit. Le opzioni disponibili includono:\n"
        "- none: Nessun dither applicato (trasparenza bit-stream pura).\n"
        "- rectangular: Dither a distribuzione rettangolare, semplice ma con energia di rumore uniforme.\n"
        "- triangular: Dither triangolare (TPDF), elimina la distorsione armonica di quantizzazione rendendo il rumore di fondo completamente acorrelato.\n"
        "- triangular-hf: Dither triangolare con shape passa-alto ad alta frequenza, sposta l'energia del rumore fuori dalla banda udibile.\n"
        "- wannamaker3: Dither shaping psicoacustico di ordine superiore ottimizzato per la percezione uditiva umana.\n"
        "- shaped5: Dither ad alto ordine con shaping aggressivo per massimizzare la gamma dinamica percepita entro i limiti della risoluzione."
    ),
    "virtual-sink": (
        "• ⚓ AGGRO: Virtual Sink & Master Clock (10-virtual-sink.conf / 10-virtual-sink.disable):\n"
        "Crea un sink audio virtuale basato su adapter + support.null-audio-sink denominato AGGRO.VirtualSink.\n"
        "- Attivo (.conf): il file è leggibile da PipeWire; con node.passive = false rimane attivo e stabile.\n"
        "- Disattivato (.disable): il file viene rinominato con estensione .disable così PipeWire lo ignora.\n"
        "- Selezione Master Clock (priority.driver):\n"
        "  • Virtual Sink (priority.driver = 2000): forza AGGRO.VirtualSink come clock master attivo del grafo.\n"
        "  • Scheda Audio Interna (priority.driver = 100): abbassa la priorità del Virtual Sink lasciando che la scheda audio interna funga da clock master."
    ),
}


def genera_contenuto_default():
    return """# --- 🧬 ⚓ AGGRO DIGITAL 2026: CONFIGURAZIONE INTEGRALE E DEFINITIVA ---
# Ottimizzato per: Kubuntu 26.04 LTS | Focus: PCM Puro & SPA 14 + SoXr
# Stato: Blindatura Tot + Regole Dither Volume Attivo

context.properties = {
    # 1. TIMING E BUFFERING
    default.allowed-formats      = [ "S16LE", "S32LE", "S24LE", "F32LE", "F64LE" ]
    default.clock.rate           = 48000
    default.clock.allowed-rates  = [ 48000, 96000 ]
    default.clock.auto-rate      = true
    default.clock.quantum        = 1024
    default.clock.min-quantum    = 1024
    default.clock.max-quantum    = 4096
    default.clock.quantum-limit  = 8192
    settings.check-quantum       = true
    settings.check-rate          = true

    # 2. [LUCCHETTO SPA] QUALITÀ GLOBALE
    node.autoconnect             = true

    # --- 🏗️ SEZIONE DEDICATA: DEFAULT SYSTEM PROPERTIES (CON PREFISSO SPA) ---
    spa.resample.method          = "soxr"
    spa.resample.quality         = 14
    spa.channelmix.quality       = 10
    spa.channelmix.lock-volumes  = true
    spa.channelmix.normalize     = false
    spa.channelmix.mix-lfe       = false
    spa.channelmix.stereo-widen  = false
    spa.channelmix.lfe-cutoff    = false
    spa.channelmix.fc-cutoff     = false
    spa.monitor.channel-volumes  = false
    spa.resample.disable         = false
    spa.channelmix.disable       = true
    spa.channelmix.upmix         = false
    spa.stream.dont-remix        = true
    spa.api.alsa.soft-mixer      = false
    spa.device.profile-set       = "analog-stereo"

}

# --- 🚀 SEZIONE DEDICATA: DEFAULT STREAM PROPERTIES (SENZA PREFISSO SPA) ---
stream.properties = {
    resample.method              = "soxr"
    resample.quality             = 14
    channelmix.quality           = 10
    channelmix.lock-volumes      = true
    channelmix.normalize         = false
    channelmix.mix-lfe           = false
    channelmix.stereo-widen      = false
    channelmix.lfe-cutoff        = false
    channelmix.fc-cutoff         = false
    monitor.channel-volumes      = false
    resample.disable             = false
    channelmix.disable           = true
    channelmix.upmix             = false
    stream.dont-remix            = true
    api.alsa.soft-mixer          = false
    device.profile-set           = "analog-stereo"
}

context.modules = [
    { name = libpipewire-module-rtkit args = { nice.level = -15 rt.prio = 85 } }
]

# --- 🎯 REGOLE DI STREAM: DITHER OTTIMIZZATO PER FLUSSI PROCESSATI ---
stream.rules = [
    # --- FORMATI A 16-BIT ---
    {
        matches = [ { media.class = "Audio/Stream" audio.format = "S16LE" } ]
        actions = { update-props = { dither.method = "none" } }
    },
    {
        matches = [ { media.class = "Audio/Stream" audio.format = "F16LE" } ]
        actions = { update-props = { dither.method = "none" } }
    },

    # --- FORMATI A 24-BIT ---
    {
        matches = [ { media.class = "Audio/Stream" audio.format = "S24LE" } ]
        actions = { update-props = { dither.method = "none" } }
    },
    {
        matches = [ { media.class = "Audio/Stream" audio.format = "S24_32LE" } ]
        actions = { update-props = { dither.method = "none" } }
    },
    {
        matches = [ { media.class = "Audio/Stream" audio.format = "F24LE" } ]
        actions = { update-props = { dither.method = "none" } }
    },

    # --- FORMATI A 32-BIT E 64-BIT ---
    {
        matches = [ { media.class = "Audio/Stream" audio.format = "S32LE" } ]
        actions = { update-props = { dither.method = "none" } }
    },
    {
        matches = [ { media.class = "Audio/Stream" audio.format = "F32LE" } ]
        actions = { update-props = { dither.method = "none" } }
    },
    {
        matches = [ { media.class = "Audio/Stream" audio.format = "F64LE" } ]
        actions = { update-props = { dither.method = "none" } }
    }
]

"""


def carica_profili_radio():
    if os.path.exists(PROFILES_PATH):
        try:
            with open(PROFILES_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and "profiles" in data and data["profiles"]:
                radio_state["active_profile"] = data.get(
                    "active_profile", next(iter(data["profiles"]))
                )
                radio_state["profiles"] = data["profiles"]
                return
        except Exception:
            pass
    salva_profili_radio()


def salva_profili_radio():
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        payload = {
            "active_profile": radio_state["active_profile"],
            "profiles": radio_state["profiles"],
        }
        with open(PROFILES_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
    except Exception as e:
        messagebox.showerror("Errore Profili", f"Impossibile salvare i profili radio:\n{e}")


def get_profilo_corrente():
    nome = radio_state["active_profile"]
    if nome not in radio_state["profiles"]:
        radio_state["profiles"][nome] = {
            "devices": {"sources": [], "sinks": [], "ports": []},
            "slots": [dict(s) for s in DEFAULT_SLOTS],
            "links": [],
        }
    return radio_state["profiles"][nome]


def ispezione_pipewire():
    sources = []
    sinks = []
    ports = []
    links = []

    try:
        res = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=4)
        if res.returncode == 0 and res.stdout:
            objs = json.loads(res.stdout)
            for obj in objs:
                props = obj.get("info", {}).get("props", {})
                obj_type = obj.get("type", "")
                if obj_type == "PipeWire:Interface:Node":
                    mclass = props.get("media.class", "")
                    desc = props.get("node.description") or props.get("node.name") or f"Node {obj.get('id')}"
                    name = props.get("node.name") or desc
                    entry = {"id": obj.get("id"), "name": name, "desc": desc}
                    if "Source" in mclass:
                        sources.append(entry)
                    elif "Sink" in mclass:
                        sinks.append(entry)
                elif obj_type == "PipeWire:Interface:Port":
                    pname = props.get("port.name")
                    if pname:
                        ports.append({
                            "id": obj.get("id"),
                            "name": pname,
                            "alias": props.get("port.alias", pname),
                            "direction": props.get("port.direction", ""),
                            "node_id": props.get("node.id"),
                        })
    except Exception:
        pass

    try:
        res_l = subprocess.run(["pw-link", "-l"], capture_output=True, text=True, timeout=4)
        if res_l.returncode == 0:
            current_out = None
            for line in res_l.stdout.splitlines():
                if not line.startswith((" ", "\t")):
                    current_out = line.strip()
                elif current_out and "->" in line:
                    target = line.replace("->", "").strip()
                    links.append([current_out, target])
    except Exception:
        pass

    return sources, sinks, ports, links


def check_e_memorizza_periferiche():
    sources, sinks, ports, _ = ispezione_pipewire()
    prof = get_profilo_corrente()
    prof["devices"] = {
        "sources": sources,
        "sinks": sinks,
        "ports": ports,
    }
    salva_profili_radio()
    aggiorna_ui_radio()


def sgancia_link_nodo(filtro_testo):
    filtro = (filtro_testo or "").strip().lower()
    if not filtro:
        return 0
    _, _, _, links = ispezione_pipewire()
    sganciati = 0
    for src, dst in links:
        if filtro in src.lower() or filtro in dst.lower():
            r = subprocess.run(["pw-link", "-d", src, dst], capture_output=True, text=True, timeout=3)
            if r.returncode == 0:
                sganciati += 1
    return sganciati


def attendi_e_sgancia_programma(slot, status_var):
    comando = slot.get("command", "").strip()
    if not comando:
        messagebox.showwarning("Comando Mancante", f"Imposta un comando per '{slot.get('label', 'Slot')}'.")
        return

    try:
        proc = subprocess.Popen(
            comando,
            shell=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception as e:
        messagebox.showerror("Avvio Fallito", f"Impossibile avviare '{comando}':\n{e}")
        return

    radio_state["running_procs"][slot["id"]] = proc
    filtro = (slot.get("node_match") or slot.get("label") or "").strip().lower()
    timeout_sec = float(slot.get("timeout", 20))
    inizio = time.monotonic()
    firme_precedenti = None
    stabile_da = None

    def _poll():
        nonlocal firme_precedenti, stabile_da
        if proc.poll() is not None:
            status_var.set(f"{slot['label']}: terminato prima del rilevamento.")
            return

        _, _, ports, links = ispezione_pipewire()
        matched_links = sorted(
            f"{s}->{d}" for s, d in links
            if filtro and (filtro in s.lower() or filtro in d.lower())
        )
        matched_ports = sorted(
            p.get("alias") or p.get("name") or ""
            for p in ports
            if filtro and filtro in (p.get("alias") or p.get("name") or "").lower()
        )
        ora = time.monotonic()

        if matched_ports or matched_links:
            firma = (tuple(matched_ports), tuple(matched_links))
            if firma == firme_precedenti:
                if stabile_da is None:
                    stabile_da = ora
                if (ora - stabile_da) >= 0.7:
                    n_sganciati = sgancia_link_nodo(filtro)
                    status_var.set(
                        f"{slot['label']}: pronto! Sganciati {n_sganciati} link. In attesa delle tue connessioni."
                    )
                    aggiorna_ui_radio()
                    return
            else:
                firme_precedenti = firma
                stabile_da = ora
            status_var.set(f"{slot['label']}: rilevato sul grafo, attendo assestamento...")
        else:
            status_var.set(f"{slot['label']}: in avvio... ({int(ora - inizio)}s / {int(timeout_sec)}s)")

        if (ora - inizio) >= timeout_sec:
            status_var.set(
                f"{slot['label']}: timeout raggiunto ({int(timeout_sec)}s). Puoi usare 'Sgancia ora' quando pronto."
            )
            return

        root.after(400, _poll)

    status_var.set(f"{slot['label']}: avviato, in attesa dei nodi PipeWire...")
    root.after(400, _poll)


def salva_connessioni_profilo():
    _, _, _, links = ispezione_pipewire()
    prof = get_profilo_corrente()
    prof["links"] = links
    salva_profili_radio()
    messagebox.showinfo(
        "Connessioni Salvate",
        f"Salvati {len(links)} collegamenti nel profilo '{radio_state['active_profile']}'.",
    )
    aggiorna_ui_radio()


def ripristina_connessioni_profilo():
    prof = get_profilo_corrente()
    links = prof.get("links", [])
    if not links:
        messagebox.showinfo("Nessun Link", "Non ci sono collegamenti salvati in questo profilo.")
        return
    applicati = 0
    for src, dst in links:
        r = subprocess.run(["pw-link", src, dst], capture_output=True, text=True, timeout=3)
        if r.returncode == 0:
            applicati += 1
    messagebox.showinfo("Ripristino Completato", f"Ripristinati {applicati}/{len(links)} collegamenti.")
    aggiorna_ui_radio()


def collega_cascata_rapida(sorgente_port, intermedio_port, uscita_port):
    coppie = []
    if sorgente_port and intermedio_port:
        coppie.append((sorgente_port, intermedio_port))
    if intermedio_port and uscita_port:
        coppie.append((intermedio_port, uscita_port))
    if not coppie and sorgente_port and uscita_port:
        coppie.append((sorgente_port, uscita_port))

    fatti = 0
    for a, b in coppie:
        r = subprocess.run(["pw-link", a, b], capture_output=True, text=True, timeout=3)
        if r.returncode == 0:
            fatti += 1
    messagebox.showinfo("Cascata Applicata", f"Collegamenti creati: {fatti}/{len(coppie)}.")
    aggiorna_ui_radio()


def _sorveglia_xterm():
    global xterm_proc, xterm_after_id
    if xterm_proc is None:
        return
    if xterm_proc.poll() is not None:
        ferma_xterm_pw_top()
        return
    xterm_after_id = root.after(500, _sorveglia_xterm)


def _adatta_dimensione_xterm(event=None):
    if xterm_proc is None or xterm_proc.poll() is not None:
        return
    xterm_host.update_idletasks()


def avvia_xterm_pw_top():
    global xterm_proc
    if xterm_proc is not None and xterm_proc.poll() is None:
        return

    xterm_host.update_idletasks()
    win_id = xterm_host.winfo_id()
    w_px = max(xterm_host.winfo_width(), 600)
    h_px = max(xterm_host.winfo_height(), 175)
    cols = max(int(w_px / 7.5), 60)
    rows = max(int(h_px / 15), 10)

    cmd = [
        "xterm",
        "-into", str(win_id),
        "-geometry", f"{cols}x{rows}",
        "-sb",
        "-bg", "#111111",
        "-fg", "#00FF66",
        "-fa", "Monospace",
        "-fs", "9",
        "-e", "pw-top",
    ]
    try:
        xterm_proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        btn_pw_start.config(state="disabled")
        btn_pw_stop.config(state="normal")
        _sorveglia_xterm()
    except FileNotFoundError:
        messagebox.showwarning(
            "xterm non trovato",
            "Il pacchetto 'xterm' non è installato.\nPuoi installarlo con: sudo apt install xterm",
        )
    except Exception as e:
        messagebox.showerror("Errore avvio xterm", f"Impossibile avviare xterm nel riquadro:\n{e}")


def ferma_xterm_pw_top():
    global xterm_proc, xterm_after_id
    if xterm_after_id is not None:
        root.after_cancel(xterm_after_id)
        xterm_after_id = None
    if xterm_proc is not None:
        if xterm_proc.poll() is None:
            xterm_proc.terminate()
            try:
                xterm_proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                xterm_proc.kill()
        xterm_proc = None
    btn_pw_start.config(state="normal")
    btn_pw_stop.config(state="disabled")


def inizializza_ambiente():
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        contenuto_base = genera_contenuto_default()
        if not os.path.exists(CONFIG_PATH):
            with open(CONFIG_PATH, "w") as f:
                f.write(contenuto_base)
        if not os.path.exists(BACKUP_PATH):
            with open(BACKUP_PATH, "w") as f:
                f.write(contenuto_base)
        if not os.path.exists(VIRTUAL_SINK_ACTIVE_PATH) and not os.path.exists(VIRTUAL_SINK_DISABLED_PATH):
            with open(VIRTUAL_SINK_ACTIVE_PATH, "w") as f:
                f.write(genera_contenuto_virtual_sink("2000"))
        carica_profili_radio()
    except Exception as e:
        messagebox.showerror("Errore Critico", f"Impossibile inizializzare file e directory:\n{e}")


def is_virtual_sink_active():
    return os.path.exists(VIRTUAL_SINK_ACTIVE_PATH)


def rileva_master_clock_iniziale():
    percorso = None
    if os.path.exists(VIRTUAL_SINK_ACTIVE_PATH):
        percorso = VIRTUAL_SINK_ACTIVE_PATH
    elif os.path.exists(VIRTUAL_SINK_DISABLED_PATH):
        percorso = VIRTUAL_SINK_DISABLED_PATH

    if percorso:
        try:
            with open(percorso, "r") as f:
                contenuto = f.read()
            match = re.search(r"priority\.driver\s*=\s*(\d+)", contenuto)
            if match and int(match.group(1)) < 1000:
                return "internal_card"
        except Exception:
            pass
    return "virtual_sink"


def get_priority_driver_value():
    return "2000" if master_clock_var.get() == "virtual_sink" else "100"


def assicura_parametri_virtual_sink(contenuto, priority_driver):
    testo = contenuto
    if re.search(r"priority\.driver\s*=\s*\d+", testo):
        testo = re.sub(
            r"priority\.driver\s*=\s*\d+",
            f"priority.driver        = {priority_driver}",
            testo,
        )
    else:
        testo = testo.replace(
            "audio.position         = [ FL FR ]",
            f"audio.position         = [ FL FR ]\n\n            # 1. SENZA SCHEDA AUDIO: il Virtual Sink DEVE essere il clock master attivo\n            priority.driver        = {priority_driver}\n            node.passive           = false",
        )

    if re.search(r"node\.passive\s*=\s*(true|false)", testo):
        testo = re.sub(
            r"node\.passive\s*=\s*(true|false)",
            "node.passive           = false",
            testo,
        )
    else:
        testo = re.sub(
            r"(priority\.driver\s*=\s*\d+)",
            r"\1\n            node.passive           = false",
            testo,
        )
    return testo


def salva_file_virtual_sink(percorso_destinazione):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    prio_val = get_priority_driver_value()
    if os.path.exists(VIRTUAL_SINK_ACTIVE_PATH):
        with open(VIRTUAL_SINK_ACTIVE_PATH, "r") as f:
            contenuto = f.read()
    elif os.path.exists(VIRTUAL_SINK_DISABLED_PATH):
        with open(VIRTUAL_SINK_DISABLED_PATH, "r") as f:
            contenuto = f.read()
    else:
        contenuto = genera_contenuto_virtual_sink(prio_val)

    contenuto = assicura_parametri_virtual_sink(contenuto, prio_val)
    with open(percorso_destinazione, "w") as f:
        f.write(contenuto)


def applica_master_clock_virtual_sink():
    try:
        if is_virtual_sink_active():
            salva_file_virtual_sink(VIRTUAL_SINK_ACTIVE_PATH)
        else:
            salva_file_virtual_sink(VIRTUAL_SINK_DISABLED_PATH)
        aggiorna_stato_virtual_sink_ui()
    except Exception as e:
        messagebox.showerror("Errore Master Clock", f"Impossibile aggiornare il Master Clock:\n{e}")


def imposta_stato_virtual_sink(attivo, mostra_avviso=True):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        if attivo:
            if os.path.exists(VIRTUAL_SINK_DISABLED_PATH) and not os.path.exists(VIRTUAL_SINK_ACTIVE_PATH):
                os.rename(VIRTUAL_SINK_DISABLED_PATH, VIRTUAL_SINK_ACTIVE_PATH)
            salva_file_virtual_sink(VIRTUAL_SINK_ACTIVE_PATH)
            if os.path.exists(VIRTUAL_SINK_DISABLED_PATH) and os.path.exists(VIRTUAL_SINK_ACTIVE_PATH):
                os.remove(VIRTUAL_SINK_DISABLED_PATH)
            var_vs_active.set(True)
            aggiorna_stato_virtual_sink_ui()
            if mostra_avviso:
                messagebox.showinfo("Virtual Sink Attivo", f"File attivato:\n{VIRTUAL_SINK_ACTIVE_PATH}")
        else:
            if os.path.exists(VIRTUAL_SINK_ACTIVE_PATH):
                salva_file_virtual_sink(VIRTUAL_SINK_ACTIVE_PATH)
                if os.path.exists(VIRTUAL_SINK_DISABLED_PATH):
                    os.remove(VIRTUAL_SINK_DISABLED_PATH)
                os.rename(VIRTUAL_SINK_ACTIVE_PATH, VIRTUAL_SINK_DISABLED_PATH)
            elif os.path.exists(VIRTUAL_SINK_DISABLED_PATH):
                salva_file_virtual_sink(VIRTUAL_SINK_DISABLED_PATH)
            else:
                salva_file_virtual_sink(VIRTUAL_SINK_DISABLED_PATH)
            var_vs_active.set(False)
            aggiorna_stato_virtual_sink_ui()
            if mostra_avviso:
                messagebox.showinfo("Virtual Sink Disattivato", f"File disattivato:\n{VIRTUAL_SINK_DISABLED_PATH}")
    except Exception as e:
        messagebox.showerror("Errore Virtual Sink", f"Impossibile aggiornare lo stato del Virtual Sink:\n{e}")


def ripristina_da_backup():
    try:
        if os.path.exists(BACKUP_PATH):
            with open(BACKUP_PATH, "r") as f:
                contenuto_backup = f.read()
            with open(CONFIG_PATH, "w") as f:
                f.write(contenuto_backup)
            messagebox.showinfo("Ripristino", "File reinstallato correttamente dal backup di sicurezza!")
        else:
            contenuto_base = genera_contenuto_default()
            with open(CONFIG_PATH, "w") as f:
                f.write(contenuto_base)
            messagebox.showwarning("Avviso", "Backup non trovato. Rigenerato il file di base.")
    except Exception as e:
        messagebox.showerror("Errore", f"Impossibile ripristinare il file:\n{e}")


def scrivi_configurazione():
    try:
        selected_resample = resample_var.get()
        selected_quality = quality_spin.get() or "14"

        rates = []
        if var_44100.get():
            rates.append("44100")
        if var_88200.get():
            rates.append("88200")
        if var_176400.get():
            rates.append("176400")
        if var_352800.get():
            rates.append("352800")
        if var_48000.get():
            rates.append("48000")
        if var_96000.get():
            rates.append("96000")
        if var_192000.get():
            rates.append("192000")
        if var_384000.get():
            rates.append("384000")

        rates_str = ", ".join(rates) if rates else "48000, 96000"

        q_val = ent_quantum.get() or "1024"
        min_q = ent_min_quantum.get() or "512"
        max_q = ent_max_quantum.get() or "8192"
        limit_q = ent_limit_quantum.get() or "8192"

        res_dis = "false" if var_res_active.get() else "true"
        mix_dis = "false" if var_mix_active.get() else "true"
        upmix_val = "true" if var_upmix_active.get() else "false"
        dont_remix_val = "true" if var_dont_remix_active.get() else "false"
        soft_mixer_val = "true" if var_sys_vol_active.get() else "false"
        monitor_vol_val = "true" if var_sys_vol_active.get() else "false"

        d16 = dither_16_var.get()
        d24 = dither_24_var.get()
        d32 = dither_32_var.get()

        config_content = f"""# --- 🧬 ⚓ AGGRO DIGITAL 2026: CONFIGURAZIONE INTEGRALE E DEFINITIVA ---
# Ottimizzato per: Kubuntu 26.04 LTS | Focus: PCM Puro & SPA 14 + SoXr
# Stato: Blindatura Tot + Regole Dither Volume Attivo

context.properties = {{
    # 1. TIMING E BUFFERING
    default.allowed-formats      = [ "S16LE", "S32LE", "S24LE", "F32LE", "F64LE" ]
    default.clock.rate           = 48000
    default.clock.allowed-rates  = [ {rates_str} ]
    default.clock.auto-rate      = true
    default.clock.quantum        = {q_val}
    default.clock.min-quantum    = {min_q}
    default.clock.max-quantum    = {max_q}
    default.clock.quantum-limit  = {limit_q}
    settings.check-quantum       = true
    settings.check-rate          = true

    # 2. [LUCCHETTO SPA] QUALITÀ GLOBALE
    node.autoconnect             = true

    # --- 🏗️ SEZIONE DEDICATA: DEFAULT SYSTEM PROPERTIES (CON PREFISSO SPA) ---
    spa.resample.method          = "{selected_resample}"
    spa.resample.quality         = {selected_quality}
    spa.channelmix.quality       = {selected_quality}
    spa.channelmix.lock-volumes  = true
    spa.channelmix.normalize     = false
    spa.channelmix.mix-lfe       = false
    spa.channelmix.stereo-widen  = false
    spa.channelmix.lfe-cutoff    = false
    spa.channelmix.fc-cutoff     = false
    spa.monitor.channel-volumes  = {monitor_vol_val}
    spa.resample.disable         = {res_dis}
    spa.channelmix.disable       = {mix_dis}
    spa.channelmix.upmix         = {upmix_val}
    spa.stream.dont-remix        = {dont_remix_val}
    spa.api.alsa.soft-mixer      = {soft_mixer_val}
    spa.device.profile-set       = "analog-stereo"

}}

# --- 🚀 SEZIONE DEDICATA: DEFAULT STREAM PROPERTIES (SENZA PREFISSO SPA) ---
stream.properties = {{
    resample.method              = "{selected_resample}"
    resample.quality             = {selected_quality}
    channelmix.quality           = {selected_quality}
    channelmix.lock-volumes      = true
    channelmix.normalize         = false
    channelmix.mix-lfe           = false
    channelmix.stereo-widen      = false
    channelmix.lfe-cutoff        = false
    channelmix.fc-cutoff         = false
    monitor.channel-volumes      = {monitor_vol_val}
    resample.disable             = {res_dis}
    channelmix.disable           = {mix_dis}
    channelmix.upmix             = {upmix_val}
    stream.dont-remix            = {dont_remix_val}
    api.alsa.soft-mixer          = {soft_mixer_val}
    device.profile-set           = "analog-stereo"
}}

context.modules = [
    {{ name = libpipewire-module-rtkit args = {{ nice.level = -15 rt.prio = 85 }} }}
]

# --- 🎯 REGOLE DI STREAM: DITHER OTTIMIZZATO PER FLUSSI PROCESSATI ---
stream.rules = [
    # --- FORMATI A 16-BIT ---
    {{
        matches = [ {{ media.class = "Audio/Stream" audio.format = "S16LE" }} ]
        actions = {{ update-props = {{ dither.method = "{d16}" }} }}
    }},
    {{
        matches = [ {{ media.class = "Audio/Stream" audio.format = "F16LE" }} ]
        actions = {{ update-props = {{ dither.method = "{d16}" }} }}
    }},

    # --- FORMATI A 24-BIT ---
    {{
        matches = [ {{ media.class = "Audio/Stream" audio.format = "S24LE" }} ]
        actions = {{ update-props = {{ dither.method = "{d24}" }} }}
    }},
    {{
        matches = [ {{ media.class = "Audio/Stream" audio.format = "S24_32LE" }} ]
        actions = {{ update-props = {{ dither.method = "{d24}" }} }}
    }},
    {{
        matches = [ {{ media.class = "Audio/Stream" audio.format = "F24LE" }} ]
        actions = {{ update-props = {{ dither.method = "{d24}" }} }}
    }},

    # --- FORMATI A 32-BIT E 64-BIT ---
    {{
        matches = [ {{ media.class = "Audio/Stream" audio.format = "S32LE" }} ]
        actions = {{ update-props = {{ dither.method = "{d32}" }} }}
    }},
    {{
        matches = [ {{ media.class = "Audio/Stream" audio.format = "F32LE" }} ]
        actions = {{ update-props = {{ dither.method = "{d32}" }} }}
    }},
    {{
        matches = [ {{ media.class = "Audio/Stream" audio.format = "F64LE" }} ]
        actions = {{ update-props = {{ dither.method = "{d32}" }} }}
    }}
]

"""
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_PATH, "w") as f:
            f.write(config_content)
        messagebox.showinfo("Successo", f"File salvato correttamente in:\n{CONFIG_PATH}")
    except Exception as e:
        messagebox.showerror("Errore", f"Impossibile scrivere il file:\n{e}")


def riavvia_motori_audio():
    try:
        subprocess.run(
            ["systemctl", "--user", "restart", "pipewire", "pipewire-pulse", "wireplumber"],
            check=True,
        )
        messagebox.showinfo("Successo", "Motori audio riavviati con successo!")
    except subprocess.CalledProcessError as e:
        messagebox.showerror("Errore", f"Impossibile riavviare i servizi audio:\n{e}")


def reset_quantum():
    ent_quantum.delete(0, tk.END)
    ent_quantum.insert(0, "1024")
    ent_min_quantum.delete(0, tk.END)
    ent_min_quantum.insert(0, "1024")
    ent_max_quantum.delete(0, tk.END)
    ent_max_quantum.insert(0, "4096")
    ent_limit_quantum.delete(0, tk.END)
    ent_limit_quantum.insert(0, "8192")


def aggiorna_testo_spiegazione(chiave):
    txt_exp.config(state="normal")
    txt_exp.delete("1.0", tk.END)
    txt_exp.insert("1.0", DETTAGLI_TECNICI.get(chiave, "Seleziona un'opzione per visualizzare i dettagli tecnici."))
    txt_exp.config(state="disabled")


def aggiorna_stato_virtual_sink_ui():
    attivo = is_virtual_sink_active()
    var_vs_active.set(attivo)
    canvas_vs.itemconfig(led_vs, fill="#00FF00" if attivo else "#555555")
    if attivo:
        lbl_vs_path.config(text=f"File attivo: {VIRTUAL_SINK_ACTIVE_PATH}", fg="#007700")
    else:
        lbl_vs_path.config(text=f"File disattivato: {VIRTUAL_SINK_DISABLED_PATH}", fg="#666666")

    if master_clock_var.get() == "virtual_sink":
        canvas_mc_vs.itemconfig(led_mc_vs, fill="#00FF00")
        canvas_mc_hw.itemconfig(led_mc_hw, fill="#555555")
    else:
        canvas_mc_vs.itemconfig(led_mc_vs, fill="#555555")
        canvas_mc_hw.itemconfig(led_mc_hw, fill="#00FF00")

    prio_val = get_priority_driver_value()
    lbl_vs_params.config(
        text=f'node.description = "⚓ AGGRO: Virtual Sink"   |   priority.driver = {prio_val}   |   node.passive = false'
    )


def aggiorna_led_stato():
    if resample_var.get() == "soxr":
        canvas_soxr.itemconfig(led_soxr, fill="#00FF00")
        canvas_speex.itemconfig(led_speex, fill="#555555")
    else:
        canvas_soxr.itemconfig(led_soxr, fill="#555555")
        canvas_speex.itemconfig(led_speex, fill="#00FF00")

    canvas_vol.itemconfig(led_vol, fill="#00FF00" if var_sys_vol_active.get() else "#555555")
    canvas_res.itemconfig(led_res, fill="#00FF00" if var_res_active.get() else "#555555")
    canvas_mix.itemconfig(led_mix, fill="#00FF00" if var_mix_active.get() else "#555555")
    canvas_up.itemconfig(led_up, fill="#00FF00" if var_upmix_active.get() else "#555555")
    canvas_dont_remix.itemconfig(led_dont_remix, fill="#00FF00" if var_dont_remix_active.get() else "#555555")

    canvas_44100.itemconfig(led_44100, fill="#00FF00" if var_44100.get() else "#555555")
    canvas_88200.itemconfig(led_88200, fill="#00FF00" if var_88200.get() else "#555555")
    canvas_176400.itemconfig(led_176400, fill="#00FF00" if var_176400.get() else "#555555")
    canvas_352800.itemconfig(led_352800, fill="#00FF00" if var_352800.get() else "#555555")

    canvas_48000.itemconfig(led_48000, fill="#00FF00" if var_48000.get() else "#555555")
    canvas_96000.itemconfig(led_96000, fill="#00FF00" if var_96000.get() else "#555555")
    canvas_192000.itemconfig(led_192000, fill="#00FF00" if var_192000.get() else "#555555")
    canvas_384000.itemconfig(led_384000, fill="#00FF00" if var_384000.get() else "#555555")

    aggiorna_stato_virtual_sink_ui()


def crea_riga_con_led(parent, text, var, command_callback, chiave_tech):
    f = ttk.Frame(parent)
    f.pack(anchor="w", padx=10, pady=2)

    cv = tk.Canvas(f, width=14, height=14, highlightthickness=0)
    cv.pack(side="left", padx=(0, 5))
    led = cv.create_oval(2, 2, 12, 12, fill="#555555", outline="#333333")

    def on_click():
        aggiorna_led_stato()
        if chiave_tech:
            aggiorna_testo_spiegazione(chiave_tech)
        if command_callback:
            command_callback()

    chk = ttk.Checkbutton(f, text=text, variable=var, command=on_click)
    chk.pack(side="left")
    return cv, led


# Inizializzazione automatica all'avvio
inizializza_ambiente()

# Configurazione GUI principale
root = tk.Tk()
root.title("Aggro Fortezza - Audio Control Center Avanzato")
root.geometry("1280x960")
root.resizable(True, True)

style = ttk.Style()
style.theme_use("clam")

paned = ttk.PanedWindow(root, orient="vertical")
paned.pack(fill="both", expand=True, padx=10, pady=(10, 8))

notebook = ttk.Notebook(paned)
paned.add(notebook, weight=3)

# --- TAB 1: SPA, RESAMPLE & VOLUME ---
tab_spa = ttk.Frame(notebook)
notebook.add(tab_spa, text="SPA, Resample & Volume")

lbl_spa_desc = tk.Label(tab_spa, text="Gestione motori di ricampionamento, opzioni di minimo intervento e volume digitale", font=("Arial", 10, "bold"))
lbl_spa_desc.pack(anchor="w", padx=10, pady=5)

frame_engine = ttk.LabelFrame(tab_spa, text="Motore di Ricampionamento & Qualità (resample.method & resample.quality)")
frame_engine.pack(fill="x", padx=10, pady=5)

resample_var = tk.StringVar(value="soxr")

f_soxr = ttk.Frame(frame_engine)
f_soxr.pack(anchor="w", padx=10, pady=2)
canvas_soxr = tk.Canvas(f_soxr, width=14, height=14, highlightthickness=0)
canvas_soxr.pack(side="left", padx=(0, 5))
led_soxr = canvas_soxr.create_oval(2, 2, 12, 12, fill="#00FF00", outline="#333333")
rb_soxr = ttk.Radiobutton(f_soxr, text="SoX Resampler (soxr) - Massima qualità e trasparenza", variable=resample_var, value="soxr", command=lambda: [aggiorna_led_stato(), aggiorna_testo_spiegazione("soxr")])
rb_soxr.pack(side="left")

f_speex = ttk.Frame(frame_engine)
f_speex.pack(anchor="w", padx=10, pady=2)
canvas_speex = tk.Canvas(f_speex, width=14, height=14, highlightthickness=0)
canvas_speex.pack(side="left", padx=(0, 5))
led_speex = canvas_speex.create_oval(2, 2, 12, 12, fill="#555555", outline="#333333")
rb_speex = ttk.Radiobutton(f_speex, text="Base SPA (speex) - Motore nativo leggero", variable=resample_var, value="speex", command=lambda: [aggiorna_led_stato(), aggiorna_testo_spiegazione("speex")])
rb_speex.pack(side="left")

frame_quality_sub = ttk.Frame(frame_engine)
frame_quality_sub.pack(fill="x", padx=10, pady=5)
lbl_quality = ttk.Label(frame_quality_sub, text="Livello Qualità (resample.quality, da 5 a 14):")
lbl_quality.pack(side="left", padx=5)

quality_spin = ttk.Spinbox(frame_quality_sub, from_=5, to=14, width=5)
quality_spin.set(14)
quality_spin.pack(side="left", padx=5)
quality_spin.bind("<FocusIn>", lambda e: aggiorna_testo_spiegazione("resample.quality"))

frame_vol = ttk.LabelFrame(tab_spa, text="Controllo Soft Mixer e Volume di Sistema")
frame_vol.pack(fill="x", padx=10, pady=5)

var_sys_vol_active = tk.BooleanVar(value=False)
canvas_vol, led_vol = crea_riga_con_led(frame_vol, "Abilita Soft Mixer ALSA e Volume (spa.api.alsa.soft-mixer & api.alsa.soft-mixer = true)", var_sys_vol_active, None, "soft-mixer")

frame_min_int = ttk.LabelFrame(tab_spa, text="Opzioni per Minimo Intervento (Bypass / Bit-Perfect)")
frame_min_int.pack(fill="x", padx=10, pady=5)

var_res_active = tk.BooleanVar(value=True)
var_mix_active = tk.BooleanVar(value=False)
var_upmix_active = tk.BooleanVar(value=False)
var_dont_remix_active = tk.BooleanVar(value=True)

canvas_res, led_res = crea_riga_con_led(frame_min_int, "Resampler attivo (Esegue conversione se i clock differiscono)", var_res_active, None, "spa.resample.disable")
canvas_mix, led_mix = crea_riga_con_led(frame_min_int, "Mixer Canali attivo (Abilita elaborazione matrice canali)", var_mix_active, None, "spa.channelmix.disable")
canvas_up, led_up = crea_riga_con_led(frame_min_int, "Upmixing Stereo attivo (Espande l'audio su più canali)", var_upmix_active, None, "spa.channelmix.upmix")
canvas_dont_remix, led_dont_remix = crea_riga_con_led(frame_min_int, "Prevenzione Rimappaggio Flussi attiva (Forza canali nativi)", var_dont_remix_active, None, "stream.dont-remix")

# --- TAB 2: CLOCK & FAMIGLIE RATES ---
tab_clock = ttk.Frame(notebook)
notebook.add(tab_clock, text="Clock & Famiglie Rate")

lbl_clock_desc = tk.Label(tab_clock, text="Selezione delle frequenze di campionamento PCM collegate ai quarzi PLL del DAC", font=("Arial", 10, "bold"))
lbl_clock_desc.pack(anchor="w", padx=10, pady=5)

frame_families = ttk.Frame(tab_clock)
frame_families.pack(fill="x", padx=10, pady=5)

f_44 = ttk.LabelFrame(frame_families, text="Quarzo PLL 1: Famiglia 44.1 kHz (CD, HD & DXD)")
f_44.pack(side="left", fill="both", expand=True, padx=5)

var_44100 = tk.BooleanVar(value=False)
var_88200 = tk.BooleanVar(value=False)
var_176400 = tk.BooleanVar(value=False)
var_352800 = tk.BooleanVar(value=False)

canvas_44100, led_44100 = crea_riga_con_led(f_44, "44100 Hz (Nativo CD)", var_44100, None, "default.clock.allowed-rates")
canvas_88200, led_88200 = crea_riga_con_led(f_44, "88200 Hz (x2)", var_88200, None, "default.clock.allowed-rates")
canvas_176400, led_176400 = crea_riga_con_led(f_44, "176400 Hz (x4)", var_176400, None, "default.clock.allowed-rates")
canvas_352800, led_352800 = crea_riga_con_led(f_44, "352800 Hz / DXD (x8)", var_352800, None, "default.clock.allowed-rates")

f_48 = ttk.LabelFrame(frame_families, text="Quarzo PLL 2: Famiglia 48.0 kHz (Video, Studio & Pro)")
f_48.pack(side="right", fill="both", expand=True, padx=5)

var_48000 = tk.BooleanVar(value=True)
var_96000 = tk.BooleanVar(value=True)
var_192000 = tk.BooleanVar(value=False)
var_384000 = tk.BooleanVar(value=False)

canvas_48000, led_48000 = crea_riga_con_led(f_48, "48000 Hz (Nativo Video/Studio)", var_48000, None, "default.clock.allowed-rates")
canvas_96000, led_96000 = crea_riga_con_led(f_48, "96000 Hz (x2)", var_96000, None, "default.clock.allowed-rates")
canvas_192000, led_192000 = crea_riga_con_led(f_48, "192000 Hz (x4)", var_192000, None, "default.clock.allowed-rates")
canvas_384000, led_384000 = crea_riga_con_led(f_48, "384000 Hz (x8)", var_384000, None, "default.clock.allowed-rates")

# --- TAB 3: QUANTUM & BUFFER ---
tab_quantum = ttk.Frame(notebook)
notebook.add(tab_quantum, text="Clock Quantum")

lbl_q_desc = tk.Label(tab_quantum, text="Gestione dinamica dei buffer e latenza personalizzabile", font=("Arial", 10, "bold"))
lbl_q_desc.pack(anchor="w", padx=10, pady=5)

frame_q_inputs = ttk.LabelFrame(tab_quantum, text="Parametri Quantum personalizzabili")
frame_q_inputs.pack(fill="x", padx=10, pady=5)


def create_row(parent, label_text, default_val):
    f = ttk.Frame(parent)
    f.pack(fill="x", padx=5, pady=3)
    lbl = ttk.Label(f, text=label_text, width=30)
    lbl.pack(side="left", padx=5)
    ent = ttk.Entry(f, width=15)
    ent.insert(0, default_val)
    ent.bind("<FocusIn>", lambda e: aggiorna_testo_spiegazione("default.clock.quantum"))
    ent.pack(side="left", padx=5)
    return ent


ent_quantum = create_row(frame_q_inputs, "default.clock.quantum:", "1024")
ent_min_quantum = create_row(frame_q_inputs, "default.clock.min-quantum:", "1024")
ent_max_quantum = create_row(frame_q_inputs, "default.clock.max-quantum:", "4096")
ent_limit_quantum = create_row(frame_q_inputs, "default.clock.quantum-limit:", "8192")

btn_reset_q = ttk.Button(frame_q_inputs, text="Ripristina Valori Base Quantum", command=reset_quantum)
btn_reset_q.pack(anchor="e", padx=10, pady=5)

# --- TAB 4: GESTIONE DITHER ---
tab_dither = ttk.Frame(notebook)
notebook.add(tab_dither, text="Gestione Dither")

lbl_dither_desc = tk.Label(tab_dither, text="Configurazione dei metodi di dithering PipeWire per modalità bit (dither.method)", font=("Arial", 10, "bold"))
lbl_dither_desc.pack(anchor="w", padx=10, pady=5)

frame_dither_opts = ttk.LabelFrame(tab_dither, text="Selezioni Metodo Dither per Profondità di Bit")
frame_dither_opts.pack(fill="x", padx=10, pady=5)

dither_choices = ["none", "rectangular", "triangular", "triangular-hf", "wannamaker3", "shaped5"]


def create_dither_selector(parent, label_text, default_val):
    f = ttk.Frame(parent)
    f.pack(fill="x", padx=5, pady=5)
    lbl = ttk.Label(f, text=label_text, width=30)
    lbl.pack(side="left", padx=5)
    var = tk.StringVar(value=default_val)
    cb = ttk.Combobox(f, textvariable=var, values=dither_choices, state="readonly", width=20)
    cb.pack(side="left", padx=5)
    cb.bind("<<ComboboxSelected>>", lambda e: aggiorna_testo_spiegazione("dither"))
    cb.bind("<FocusIn>", lambda e: aggiorna_testo_spiegazione("dither"))
    return var


dither_16_var = create_dither_selector(frame_dither_opts, "Formati 16-bit (S16LE / F16LE):", "none")
dither_24_var = create_dither_selector(frame_dither_opts, "Formati 24-bit (S24LE / S24_32LE / F24LE):", "none")
dither_32_var = create_dither_selector(frame_dither_opts, "Formati 32/64-bit (S32LE / F32LE / F64LE):", "none")

# --- TAB 5: ⚓ AGGRO: VIRTUAL SINK ---
tab_vs = ttk.Frame(notebook)
notebook.add(tab_vs, text="⚓ AGGRO: Virtual Sink")

lbl_vs_desc = tk.Label(
    tab_vs,
    text="Gestione attivazione/disattivazione del sink virtuale (attivo: .conf | disattivato: .disable)",
    font=("Arial", 10, "bold"),
)
lbl_vs_desc.pack(anchor="w", padx=10, pady=5)

frame_vs_ctrl = ttk.LabelFrame(tab_vs, text="Stato e Controllo File 10-virtual-sink")
frame_vs_ctrl.pack(fill="x", padx=10, pady=5)

var_vs_active = tk.BooleanVar(value=is_virtual_sink_active())

f_vs_led = ttk.Frame(frame_vs_ctrl)
f_vs_led.pack(anchor="w", padx=10, pady=5)
canvas_vs = tk.Canvas(f_vs_led, width=14, height=14, highlightthickness=0)
canvas_vs.pack(side="left", padx=(0, 6))
led_vs = canvas_vs.create_oval(2, 2, 12, 12, fill="#555555", outline="#333333")

chk_vs = ttk.Checkbutton(
    f_vs_led,
    text="⚓ AGGRO: Virtual Sink attivo (10-virtual-sink.conf)",
    variable=var_vs_active,
    command=lambda: [imposta_stato_virtual_sink(var_vs_active.get(), mostra_avviso=True), aggiorna_testo_spiegazione("virtual-sink")],
)
chk_vs.pack(side="left")

f_vs_btns = ttk.Frame(frame_vs_ctrl)
f_vs_btns.pack(anchor="w", padx=10, pady=5)

btn_vs_enable = ttk.Button(
    f_vs_btns,
    text="Attiva Virtual Sink (.conf)",
    command=lambda: [imposta_stato_virtual_sink(True, mostra_avviso=True), aggiorna_testo_spiegazione("virtual-sink")],
)
btn_vs_enable.pack(side="left", padx=(0, 8))

btn_vs_disable = ttk.Button(
    f_vs_btns,
    text="Disattiva Virtual Sink (.disable)",
    command=lambda: [imposta_stato_virtual_sink(False, mostra_avviso=True), aggiorna_testo_spiegazione("virtual-sink")],
)
btn_vs_disable.pack(side="left", padx=(0, 8))

btn_vs_info = ttk.Button(
    f_vs_btns,
    text="Mostra Dettaglio Tecnico",
    command=lambda: aggiorna_testo_spiegazione("virtual-sink"),
)
btn_vs_info.pack(side="left")

lbl_vs_path = tk.Label(frame_vs_ctrl, text="", font=("Arial", 9, "italic"))
lbl_vs_path.pack(anchor="w", padx=10, pady=(2, 8))

frame_vs_mc = ttk.LabelFrame(tab_vs, text="Selezione Master Clock (priority.driver)")
frame_vs_mc.pack(fill="x", padx=10, pady=5)

master_clock_var = tk.StringVar(value=rileva_master_clock_iniziale())

f_mc_vs = ttk.Frame(frame_vs_mc)
f_mc_vs.pack(anchor="w", padx=10, pady=3)
canvas_mc_vs = tk.Canvas(f_mc_vs, width=14, height=14, highlightthickness=0)
canvas_mc_vs.pack(side="left", padx=(0, 6))
led_mc_vs = canvas_mc_vs.create_oval(2, 2, 12, 12, fill="#00FF00", outline="#333333")
rb_mc_vs = ttk.Radiobutton(
    f_mc_vs,
    text="⚓ AGGRO: Virtual Sink come Master Clock (priority.driver = 2000)",
    variable=master_clock_var,
    value="virtual_sink",
    command=lambda: [applica_master_clock_virtual_sink(), aggiorna_testo_spiegazione("virtual-sink")],
)
rb_mc_vs.pack(side="left")

f_mc_hw = ttk.Frame(frame_vs_mc)
f_mc_hw.pack(anchor="w", padx=10, pady=3)
canvas_mc_hw = tk.Canvas(f_mc_hw, width=14, height=14, highlightthickness=0)
canvas_mc_hw.pack(side="left", padx=(0, 6))
led_mc_hw = canvas_mc_hw.create_oval(2, 2, 12, 12, fill="#555555", outline="#333333")
rb_mc_hw = ttk.Radiobutton(
    f_mc_hw,
    text="Scheda Audio Interna come Master Clock (priority.driver = 100 sul Virtual Sink)",
    variable=master_clock_var,
    value="internal_card",
    command=lambda: [applica_master_clock_virtual_sink(), aggiorna_testo_spiegazione("virtual-sink")],
)
rb_mc_hw.pack(side="left")

frame_vs_params = ttk.LabelFrame(tab_vs, text="Parametri Chiave Applicati nel Virtual Sink")
frame_vs_params.pack(fill="x", padx=10, pady=5)
lbl_vs_params = tk.Label(
    frame_vs_params,
    text='node.description = "⚓ AGGRO: Virtual Sink"   |   priority.driver = 2000   |   node.passive = false',
    font=("Arial", 9),
    anchor="w",
)
lbl_vs_params.pack(fill="x", padx=10, pady=6)

# --- TAB 6: SALVATAGGIO, RIPRISTINO E GESTIONE MOTORI ---
tab_control = ttk.Frame(notebook)
notebook.add(tab_control, text="Salvataggio & Gestione")

lbl_ctrl_desc = tk.Label(tab_control, text="Gestione file di configurazione, backup e riavvio dei servizi audio", font=("Arial", 10, "bold"))
lbl_ctrl_desc.pack(anchor="center", pady=10)

btn_save = ttk.Button(tab_control, text="Salva Configurazione su File", command=scrivi_configurazione)
btn_save.pack(anchor="center", pady=5)

btn_restore = ttk.Button(tab_control, text="Reinstalla File di Base (da Backup)", command=ripristina_da_backup)
btn_restore.pack(anchor="center", pady=5)

btn_restart = ttk.Button(tab_control, text="Riavvia PipeWire, Pulse & WirePlumber", command=riavvia_motori_audio)
btn_restart.pack(anchor="center", pady=10)

lbl_info = tk.Label(tab_control, text=f"File attivo gestito in:\n{CONFIG_PATH}", font=("Arial", 9, "italic"), fg="gray")
lbl_info.pack(anchor="center", pady=5)

# --- TAB 7: RADIO & CATENA (2 MIC + CARLA + BUTT + XTERM PW-TOP) ---
tab_radio = ttk.Frame(notebook)
notebook.add(tab_radio, text="Radio & Catena")

radio_status_var = tk.StringVar(value="Pronto: esegui Check Periferiche o avvia Carla / butt uno alla volta.")

frame_prof = ttk.LabelFrame(tab_radio, text="1. Profilo Radio & Check Periferiche in Memoria")
frame_prof.pack(fill="x", padx=10, pady=4)

ttk.Label(frame_prof, text="Profilo:").pack(side="left", padx=(8, 4), pady=5)
combo_profilo = ttk.Combobox(
    frame_prof,
    values=list(radio_state["profiles"].keys()),
    width=22,
)
combo_profilo.set(radio_state["active_profile"])
combo_profilo.pack(side="left", padx=4)

entry_nuovo_prof = ttk.Entry(frame_prof, width=18)
entry_nuovo_prof.pack(side="left", padx=(10, 4))


def crea_o_seleziona_profilo():
    nuovo = entry_nuovo_prof.get().strip() or combo_profilo.get().strip()
    if not nuovo:
        return
    radio_state["active_profile"] = nuovo
    get_profilo_corrente()
    salva_profili_radio()
    combo_profilo["values"] = list(radio_state["profiles"].keys())
    combo_profilo.set(nuovo)
    aggiorna_ui_radio()


ttk.Button(frame_prof, text="Usa / Crea Profilo", command=crea_o_seleziona_profilo).pack(side="left", padx=4)
ttk.Button(frame_prof, text="Check & Memorizza Periferiche", command=check_e_memorizza_periferiche).pack(side="left", padx=8)

lbl_mem_dev = ttk.Label(frame_prof, text="Periferiche in memoria: 0 sorgenti, 0 sink", font=("Arial", 9, "italic"))
lbl_mem_dev.pack(side="left", padx=10)

frame_slots = ttk.LabelFrame(tab_radio, text="2. Avvio Programmi Uno alla Volta (con Icona, Etichetta e Percorso Modificabili)")
frame_slots.pack(fill="x", padx=10, pady=4)

frame_slots_list = ttk.Frame(frame_slots)
frame_slots_list.pack(fill="x", padx=6, pady=4)

lbl_radio_stato = ttk.Label(frame_slots, textvariable=radio_status_var, font=("Arial", 9, "bold"))
lbl_radio_stato.pack(anchor="w", padx=8, pady=(0, 6))

frame_chain = ttk.LabelFrame(tab_radio, text="3. Collegamento a Cascata & Salvataggio Connessioni")
frame_chain.pack(fill="x", padx=10, pady=4)

cb_src = ttk.Combobox(frame_chain, width=32, state="readonly")
cb_mid = ttk.Combobox(frame_chain, width=32, state="readonly")
cb_dst = ttk.Combobox(frame_chain, width=32, state="readonly")

ttk.Label(frame_chain, text="Sorgente (Mic/Player):").grid(row=0, column=0, padx=6, pady=3, sticky="w")
cb_src.grid(row=0, column=1, padx=4, pady=3)
ttk.Label(frame_chain, text="→ Stadio (Carla/Sink):").grid(row=0, column=2, padx=6, pady=3, sticky="w")
cb_mid.grid(row=0, column=3, padx=4, pady=3)
ttk.Label(frame_chain, text="→ Uscita:").grid(row=0, column=4, padx=6, pady=3, sticky="w")
cb_dst.grid(row=0, column=5, padx=4, pady=3)

ttk.Button(
    frame_chain,
    text="Collega Cascata",
    command=lambda: collega_cascata_rapida(cb_src.get(), cb_mid.get(), cb_dst.get()),
).grid(row=1, column=0, columnspan=2, padx=6, pady=5, sticky="w")

ttk.Button(frame_chain, text="Salva Connessioni Profilo", command=salva_connessioni_profilo).grid(row=1, column=2, padx=4, pady=5)
ttk.Button(frame_chain, text="Ripristina Connessioni Salvate", command=ripristina_connessioni_profilo).grid(row=1, column=3, columnspan=2, padx=4, pady=5)

frame_pw_top = ttk.LabelFrame(tab_radio, text="4. Terminale Live PipeWire (xterm - pw-top)")
frame_pw_top.pack(fill="x", expand=False, padx=10, pady=4)

f_pw_ctrl = ttk.Frame(frame_pw_top)
f_pw_ctrl.pack(fill="x", padx=5, pady=(4, 2))

btn_pw_start = ttk.Button(f_pw_ctrl, text="Avvia pw-top in xterm", command=avvia_xterm_pw_top)
btn_pw_start.pack(side="left", padx=(0, 6))

btn_pw_stop = ttk.Button(f_pw_ctrl, text="Ferma xterm", command=ferma_xterm_pw_top, state="disabled")
btn_pw_stop.pack(side="left")

xterm_host = tk.Frame(frame_pw_top, height=175, bg="#111111")
xterm_host.pack(fill="x", expand=False, padx=5, pady=5)
xterm_host.pack_propagate(False)
xterm_host.bind("<Configure>", _adatta_dimensione_xterm)


def modifica_slot_dialog(slot):
    win = tk.Toplevel(root)
    win.title(f"Modifica Pulsante - {slot.get('label', '')}")
    win.geometry("460x210")

    ttk.Label(win, text="Etichetta:").grid(row=0, column=0, padx=8, pady=6, sticky="w")
    e_lbl = ttk.Entry(win, width=35)
    e_lbl.insert(0, slot.get("label", ""))
    e_lbl.grid(row=0, column=1, padx=8, pady=6)

    ttk.Label(win, text="Percorso / Comando:").grid(row=1, column=0, padx=8, pady=6, sticky="w")
    e_cmd = ttk.Entry(win, width=35)
    e_cmd.insert(0, slot.get("command", ""))
    e_cmd.grid(row=1, column=1, padx=8, pady=6)

    ttk.Label(win, text="Icona (Emoji o percorso img):").grid(row=2, column=0, padx=8, pady=6, sticky="w")
    e_ico = ttk.Entry(win, width=35)
    e_ico.insert(0, slot.get("icon", ""))
    e_ico.grid(row=2, column=1, padx=8, pady=6)

    ttk.Label(win, text="Filtro Nodo PipeWire:").grid(row=3, column=0, padx=8, pady=6, sticky="w")
    e_flt = ttk.Entry(win, width=35)
    e_flt.insert(0, slot.get("node_match", slot.get("label", "")))
    e_flt.grid(row=3, column=1, padx=8, pady=6)

    def _salva():
        slot["label"] = e_lbl.get().strip() or "Programma"
        slot["command"] = e_cmd.get().strip()
        slot["icon"] = e_ico.get().strip()
        slot["node_match"] = e_flt.get().strip() or slot["label"]
        salva_profili_radio()
        aggiorna_ui_radio()
        win.destroy()

    ttk.Button(win, text="Salva Slot", command=_salva).grid(row=4, column=1, padx=8, pady=10, sticky="e")


def aggiorna_ui_radio():
    prof = get_profilo_corrente()
    devs = prof.get("devices", {})
    srcs = devs.get("sources", [])
    snks = devs.get("sinks", [])
    ports = devs.get("ports", [])

    lbl_mem_dev.config(
        text=f"Periferiche in memoria: {len(srcs)} sorgenti, {len(snks)} sink, {len(ports)} porte | Link salvati: {len(prof.get('links', []))}"
    )

    out_ports = [p.get("alias") or p.get("name") for p in ports if p.get("direction") == "out"]
    in_ports = [p.get("alias") or p.get("name") for p in ports if p.get("direction") == "in"]
    cb_src["values"] = out_ports
    cb_mid["values"] = in_ports + out_ports
    cb_dst["values"] = in_ports

    for child in frame_slots_list.winfo_children():
        child.destroy()
    radio_state["photo_refs"].clear()

    for slot in prof.get("slots", []):
        row = ttk.Frame(frame_slots_list)
        row.pack(fill="x", padx=4, pady=3)

        ico_val = slot.get("icon", "")
        img = None
        if ico_val and os.path.isfile(ico_val):
            try:
                img = tk.PhotoImage(file=ico_val)
                radio_state["photo_refs"].append(img)
            except Exception:
                img = None

        btn_text = f"{'' if img else (ico_val + ' ')}{slot.get('label', 'Slot')}"
        btn = ttk.Button(
            row,
            text=btn_text,
            image=img,
            compound="left" if img else "none",
            width=22,
            command=lambda s=slot: attendi_e_sgancia_programma(s, radio_status_var),
        )
        btn.pack(side="left", padx=(0, 6))

        ttk.Button(
            row,
            text="Sgancia ora",
            command=lambda s=slot: radio_status_var.set(
                f"{s['label']}: sganciati {sgancia_link_nodo(s.get('node_match') or s.get('label'))} link."
            ),
        ).pack(side="left", padx=(0, 6))

        ttk.Button(
            row,
            text="Modifica (Icona / Etichetta / Percorso)",
            command=lambda s=slot: modifica_slot_dialog(s),
        ).pack(side="left")


# --- RIQUADRO CONDIVISO NEL PANEDWINDOW PER LE SPIEGAZIONI DINAMICHE ---
frame_global_exp = ttk.LabelFrame(paned, text="Dettaglio Tecnico ed Esaustivo dell'Opzione Selezionata")
txt_exp = tk.Text(frame_global_exp, wrap="word", height=8, bg="#f4f4f4", font=("Arial", 9))
txt_exp.pack(fill="both", expand=True, padx=5, pady=5)

txt_exp.insert(
    "1.0",
    "Benvenuto in Aggro Fortezza - Audio Control Center.\n"
    "Seleziona o clicca una qualsiasi opzione tra i comandi e le schede per visualizzare in questo riquadro "
    "la spiegazione tecnica dettagliata ed esaustiva di cosa l'opzione sta compiendo sul motore audio di sistema.",
)
txt_exp.config(state="disabled")
paned.add(frame_global_exp, weight=1)


def on_chiudi_app():
    ferma_xterm_pw_top()
    root.destroy()


root.protocol("WM_DELETE_WINDOW", on_chiudi_app)

aggiorna_led_stato()
aggiorna_ui_radio()

root.mainloop()
