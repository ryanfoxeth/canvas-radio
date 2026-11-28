#include <gb/gb.h>
#include "canvas_catalog.inc"
#include "music.h"

#ifdef CANVAS_HAS_ALTERNATE_MUSIC
#include "lofi_score.h"
#define LOFI_KEY_GATE 177u
#endif

#define STEP(n) (1u << (n))
#define STEP_CLOCK 3600u
#define DEFAULT_QUEUE_BARS 4u
/* TAC's divide-by-1024 clock is 8192 Hz at CGB double speed. */
#define TIMER_RELOAD_FAST 119u
#define TIMER_RELOAD_NORMAL 188u

typedef struct Groove {
    uint16_t melody;
    uint16_t extra_melody;
    uint16_t bass;
    uint16_t reply;
    uint16_t kick;
    uint16_t snare;
    uint16_t hat;
    uint16_t swing;
    uint8_t lead_length;
    uint8_t bass_length;
} Groove;

typedef struct PulsePatch {
    uint8_t lead_duty;
    uint8_t lead_envelope;
    uint8_t reply_duty;
    uint8_t reply_envelope;
} PulsePatch;

typedef struct PreparedProfile {
    MusicProfile profile;
#ifdef CANVAS_HAS_ALTERNATE_MUSIC
    uint8_t track;
#endif
    uint8_t lead_duration;
    uint8_t reply_duration;
    uint8_t bass_duration;
} PreparedProfile;

#ifdef CANVAS_HAS_ALTERNATE_MUSIC
static const MusicProfile lofi_profile = {
    MUSIC_LOFI_TONIC, 1u, MUSIC_LOFI_BPM, 0u, 3u, 0u, 2u, 0u
};
#endif

static const Groove grooves[] = {
    /* Straight eighths with a backbeat. */
    {
        STEP(0) | STEP(2) | STEP(4) | STEP(8) | STEP(10) | STEP(12),
        STEP(6) | STEP(11) | STEP(14),
        STEP(0) | STEP(4) | STEP(8) | STEP(12),
        STEP(4) | STEP(12),
        STEP(0) | STEP(8),
        STEP(4) | STEP(12),
        STEP(2) | STEP(6) | STEP(10) | STEP(14),
        0u, 2u, 3u
    },
    /* Uneven subdivisions with answers between phrases. */
    {
        STEP(0) | STEP(3) | STEP(7) | STEP(8) | STEP(11) | STEP(15),
        STEP(5) | STEP(13),
        STEP(0) | STEP(4) | STEP(8) | STEP(11) | STEP(12),
        STEP(3) | STEP(7) | STEP(11) | STEP(15),
        STEP(0) | STEP(10),
        STEP(4) | STEP(12),
        STEP(3) | STEP(7) | STEP(11) | STEP(15),
        690u, 2u, 2u
    },
    /* Syncopated sixteenths and a walking bass. */
    {
        STEP(0) | STEP(3) | STEP(6) | STEP(9) | STEP(12) | STEP(14),
        STEP(2) | STEP(5) | STEP(11) | STEP(15),
        STEP(0) | STEP(3) | STEP(6) | STEP(8) | STEP(11) | STEP(14),
        STEP(2) | STEP(7) | STEP(10) | STEP(15),
        STEP(0) | STEP(6) | STEP(8) | STEP(11),
        STEP(4) | STEP(12),
        STEP(2) | STEP(5) | STEP(7) | STEP(10) | STEP(13) | STEP(15),
        160u, 1u, 2u
    },
    /* Sustained notes with room between the voices. */
    {
        STEP(0) | STEP(6) | STEP(10),
        STEP(3) | STEP(14),
        STEP(0) | STEP(8),
        STEP(4) | STEP(12),
        STEP(0),
        STEP(12),
        STEP(6) | STEP(14),
        0u, 4u, 7u
    },
};

static const PulsePatch patches[] = {
    { 0x40u, 0x85u, 0x80u, 0x54u }, /* Round */
    { 0x80u, 0xA3u, 0x00u, 0x63u }, /* Bright */
    { 0x00u, 0x95u, 0x40u, 0x52u }, /* Thin lead, softer reply */
    { 0xC0u, 0x76u, 0x80u, 0x56u }, /* Soft sustained pair */
};

static const uint8_t wave_shapes[][16] = {
    { 0x89u, 0xABu, 0xCDu, 0xEEu, 0xEEu, 0xEDu, 0xCBu, 0xA9u,
      0x87u, 0x65u, 0x43u, 0x22u, 0x22u, 0x23u, 0x45u, 0x67u },
    { 0x01u, 0x23u, 0x45u, 0x67u, 0x89u, 0xABu, 0xCDu, 0xEFu,
      0xFEu, 0xDCu, 0xBAu, 0x98u, 0x76u, 0x54u, 0x32u, 0x10u },
    { 0xDFu, 0xDCu, 0xBDu, 0xDBu, 0xAAu, 0xBEu, 0xC9u, 0x87u,
      0x71u, 0x02u, 0x34u, 0x24u, 0x56u, 0x46u, 0x34u, 0x8Bu },
    { 0x12u, 0x35u, 0x8Bu, 0xEFu, 0xDBu, 0xAAu, 0xBAu, 0x89u,
      0x9Cu, 0xDBu, 0x85u, 0x42u, 0x12u, 0x35u, 0x53u, 0x21u },
};

static const uint8_t scales[][7] = {
    { 0u, 2u, 4u, 5u, 7u, 9u, 11u },
    { 0u, 2u, 3u, 5u, 7u, 8u, 10u },
    { 0u, 2u, 3u, 5u, 7u, 9u, 10u },
    { 0u, 2u, 4u, 7u, 9u },
};

static const uint8_t progressions[][4][4] = {
    { { 0u, 4u, 5u, 3u }, { 0u, 3u, 1u, 4u }, { 0u, 2u, 3u, 4u }, { 0u, 5u, 1u, 4u } },
    { { 0u, 5u, 2u, 6u }, { 0u, 3u, 5u, 4u }, { 0u, 2u, 6u, 3u }, { 0u, 6u, 5u, 6u } },
    { { 0u, 3u, 0u, 3u }, { 0u, 2u, 3u, 0u }, { 0u, 6u, 3u, 1u }, { 0u, 1u, 2u, 3u } },
    { { 0u, 3u, 4u, 3u }, { 0u, 4u, 1u, 3u }, { 0u, 2u, 4u, 3u }, { 0u, 3u, 1u, 4u } },
};

/* Rounded DMG pulse periods for MIDI 36 through 95. The wave channel
 * plays the same register value an octave lower. */
static const uint16_t periods[] = {
      44u,  157u,  263u,  363u,  457u,  547u,  631u,  711u,  786u,  856u,  923u,  986u,
    1046u, 1102u, 1155u, 1205u, 1253u, 1297u, 1339u, 1379u, 1417u, 1452u, 1486u, 1517u,
    1547u, 1575u, 1602u, 1627u, 1650u, 1673u, 1694u, 1714u, 1732u, 1750u, 1767u, 1783u,
    1798u, 1812u, 1825u, 1837u, 1849u, 1860u, 1871u, 1881u, 1890u, 1899u, 1907u, 1915u,
    1923u, 1930u, 1936u, 1943u, 1949u, 1954u, 1959u, 1964u, 1969u, 1974u, 1978u, 1982u,
};

static MusicProfile current;
#ifdef CANVAS_HAS_ALTERNATE_MUSIC
static uint8_t current_track;
static uint16_t lofi_key_period;
#endif
static const Groove *groove;
static const PulsePatch *patch;
static uint16_t phase;
static uint16_t phase_per_tick;
static uint8_t lead_duration;
static uint8_t reply_duration;
static uint8_t bass_duration;
static uint8_t next_step;
static uint8_t bar;
static uint8_t melody_index;
static uint8_t motif[4];
static uint8_t progression;
static uint8_t lead_root;
static uint8_t pulse1_ticks;
static uint8_t pulse2_ticks;
static uint8_t wave_ticks;
static uint8_t noise_ticks;
static uint8_t playing;
static PreparedProfile queued;
volatile uint16_t queued_bars;
static volatile uint8_t queue_paused;
static volatile uint8_t transition_ready;

static uint8_t scale_note(uint8_t root, uint8_t degree) {
    const uint8_t scale_size = current.mode == 3u ? 5u : 7u;

    while (degree >= scale_size) {
        degree -= scale_size;
        root += 12u;
    }
    return root + scales[current.mode][degree];
}

static uint8_t melody_note(uint8_t chord, uint8_t step) {
    uint8_t position = melody_index++ & 3u;
    uint8_t degree = chord + motif[position];
    uint8_t note;

    if ((bar & 4u) && position == 2u) {
        ++degree;
    }
    if ((bar == 3u || bar == 7u) && step >= 12u) {
        degree = chord;
    }
    note = scale_note(lead_root, degree);
    return note <= 88u ? note : note - 12u;
}

static void lead_note(uint8_t note, uint8_t step) {
    uint16_t period = periods[note - 36u];
    uint8_t envelope = patch->lead_envelope;

    if (step & 3u) {
        envelope -= 0x10u;
    }
    NR11_REG = patch->lead_duty;
    NR12_REG = envelope;
    NR13_REG = (uint8_t)period;
    NR14_REG = (uint8_t)(0x80u | (period >> 8));
    pulse1_ticks = lead_duration;
}

static void reply_note(uint8_t chord, uint8_t step) {
    uint8_t interval = 2u;
    uint16_t period;

    if (step & 8u) {
        interval = current.mode == 3u ? 3u : 4u;
    }
    period = periods[scale_note(lead_root - 12u, chord + interval) - 36u];
    NR21_REG = patch->reply_duty;
    NR22_REG = patch->reply_envelope;
    NR23_REG = (uint8_t)period;
    NR24_REG = (uint8_t)(0x80u | (period >> 8));
    pulse2_ticks = reply_duration;
}

static void bass_note(uint8_t chord, uint8_t step) {
    uint8_t note = scale_note(36u + current.tonic, chord);
    uint16_t period;

    if ((step & 7u) != 0u) {
        note += 7u;
    }
    period = periods[note + 12u - 36u];
    NR32_REG = current.texture == 0u ? 0x40u : 0x60u;
    NR33_REG = (uint8_t)period;
    NR34_REG = (uint8_t)(0x80u | (period >> 8));
    wave_ticks = bass_duration;
}

static void drum_hit(uint8_t envelope, uint8_t tone, uint8_t ticks) {
    NR42_REG = envelope;
    NR43_REG = tone;
    NR44_REG = 0x80u;
    noise_ticks = ticks;
}

static void play_drums(uint16_t beat) {
    if (current.density == 0u) {
        return;
    }
    if (groove->kick & beat) {
        drum_hit(0x51u, current.texture < 2u ? 0x63u : 0x55u, 5u);
    } else if (groove->snare & beat) {
        drum_hit(0x41u, current.texture < 2u ? 0x44u : 0x4Bu, 4u);
    } else if (current.density >= 2u && (groove->hat & beat)) {
        drum_hit(0x21u, current.texture < 2u ? 0x12u : 0x27u, 3u);
    }
}

static void play_generated_step(uint8_t step) {
    const uint16_t beat = STEP(step);
    const uint8_t chord = progressions[current.mode][progression][bar & 3u];
    uint16_t melody = groove->melody;

    if (!step) {
        melody_index = 0u;
    }

    if (current.density == 3u || (current.density == 2u && (bar & 1u))) {
        melody |= groove->extra_melody;
    }
    if (current.density == 0u && current.groove != 3u) {
        melody &= STEP(0) | STEP(3) | STEP(6) | STEP(8) | STEP(12);
    }
    if (melody & beat) {
        lead_note(melody_note(chord, step), step);
    }
    if (groove->bass & beat && (current.density || !(step & 7u))) {
        bass_note(chord, step);
    }
    if (current.density >= 2u && (groove->reply & beat)) {
        reply_note(chord, step);
    }
    play_drums(beat);
}

#ifdef CANVAS_HAS_ALTERNATE_MUSIC
static void set_lofi_key_wave(const uint8_t *samples, uint8_t level) {
    /* CGB wave RAM can be written reliably while its DAC is disabled. */
    NR30_REG = 0u;
    for (uint8_t i = 0u; i != 16u; ++i) {
        AUD3WAVE[i] = samples[i];
    }
    NR30_REG = 0x80u;
    NR32_REG = level;
    NR33_REG = (uint8_t)lofi_key_period;
    NR34_REG = (uint8_t)(0x80u | (lofi_key_period >> 8));
}

static void play_lofi_step(uint8_t step) {
    const LofiStep *notes = &lofi_score[bar & 3u][step];
    uint16_t period;

    if (notes->twinkle) {
        lofi_key_period = periods[notes->twinkle - 24u];
        set_lofi_key_wave(lofi_keys_wave, 0x40u);
        wave_ticks = LOFI_KEY_GATE;
    }
    if (notes->bass) {
        period = periods[notes->bass - 36u];
        NR11_REG = 0x80u;
        NR12_REG = (step & 1u) ? 0x27u : 0x37u;
        NR13_REG = (uint8_t)period;
        NR14_REG = (uint8_t)(0x80u | (period >> 8));
        pulse1_ticks = 24u;
    }
    if (notes->hook) {
        period = periods[notes->hook - 36u];
        NR21_REG = 0x80u;
        NR22_REG = 0x25u;
        NR23_REG = (uint8_t)period;
        NR24_REG = (uint8_t)(0x80u | (period >> 8));
        pulse2_ticks = 11u;
    }
    switch (notes->drum) {
        case LOFI_KICK: drum_hit(0xA1u, 0x6bu, 5u); break;
        case LOFI_SNARE: drum_hit(0x81u, 0x46u, 5u); break;
        case LOFI_HAT: drum_hit(0x11u, 0x14u, 1u); break;
        default: break;
    }
}
#endif

static void play_step(void) {
    const uint8_t step = next_step;

#ifdef CANVAS_HAS_ALTERNATE_MUSIC
    if (current_track == MUSIC_TRACK_LOFI) {
        play_lofi_step(step);
    } else {
        play_generated_step(step);
    }
#else
    play_generated_step(step);
#endif
    next_step = (step + 1u) & 15u;
    if (!next_step) {
        bar = (bar + 1u) & 7u;
    }
}

static void silence_voices(void) {
    NR51_REG = 0u;
    NR12_REG = 0u;
    NR22_REG = 0u;
    NR30_REG = 0u;
    NR42_REG = 0u;
}

static volatile uint8_t music_output_enabled = 1u;

void music_set_enabled(uint8_t enabled) {
    CRITICAL {
        music_output_enabled = enabled != 0u;
        NR51_REG = playing && music_output_enabled ? 0xffu : 0u;
    }
}

const MusicProfile *music_track_profile(const MusicProfile *profile, uint8_t track) {
#ifdef CANVAS_HAS_ALTERNATE_MUSIC
    return track == MUSIC_TRACK_LOFI ? &lofi_profile : profile;
#else
    (void)track;
    return profile;
#endif
}

static void prepare_profile(PreparedProfile *prepared, const MusicProfile *profile, uint8_t track) {
    MusicProfile *settings = &prepared->profile;
    const Groove *rhythm;
    uint8_t ticks_per_step;

#ifdef CANVAS_HAS_ALTERNATE_MUSIC
    prepared->track = track == MUSIC_TRACK_LOFI ? MUSIC_TRACK_LOFI : MUSIC_TRACK_GENERATED;
#endif
    *settings = *music_track_profile(profile, track);
    settings->tonic %= 12u;
    settings->mode &= 3u;
    settings->groove &= 3u;
    settings->instrument &= 3u;
    settings->texture &= 3u;
    settings->density &= 3u;
    if (settings->tempo < 55u) {
        settings->tempo = 55u;
    } else if (settings->tempo > 155u) {
        settings->tempo = 155u;
    }

    rhythm = &grooves[settings->groove];
    ticks_per_step = (uint8_t)(900u / settings->tempo);
    prepared->lead_duration = ticks_per_step * rhythm->lead_length - 1u;
    prepared->reply_duration = ticks_per_step * (settings->groove == 3u ? 5u : 2u) - 1u;
    prepared->bass_duration = ticks_per_step * rhythm->bass_length - 1u;
}

static void start_profile(const PreparedProfile *prepared) {
    const uint8_t *wave;

    silence_voices();
    current = prepared->profile;
#ifdef CANVAS_HAS_ALTERNATE_MUSIC
    current_track = prepared->track;
#endif
    groove = &grooves[current.groove];
    patch = &patches[current.instrument];
    lead_duration = prepared->lead_duration;
    reply_duration = prepared->reply_duration;
    bass_duration = prepared->bass_duration;
    progression = current.seed & 3u;
    lead_root = 60u + current.tonic;
    if (lead_root > 67u) {
        lead_root -= 12u;
    }
    motif[0] = (current.seed & 4u) >> 1;
    motif[1] = 1u + ((current.seed >> 3) & 3u);
    motif[2] = (current.seed >> 5) & 3u;
    motif[3] = (current.seed >> 7) + ((current.seed >> 3) & 1u);

    phase = 0u;
    phase_per_tick = (uint16_t)current.tempo << 2;
    next_step = 0u;
    bar = 0u;
    pulse1_ticks = 0u;
    pulse2_ticks = 0u;
    wave_ticks = 0u;
    noise_ticks = 0u;

    wave = wave_shapes[current.texture];
#ifdef CANVAS_HAS_ALTERNATE_MUSIC
    if (current_track == MUSIC_TRACK_LOFI) wave = lofi_keys_wave;
#endif
    for (uint8_t i = 0u; i != 16u; ++i) {
        AUD3WAVE[i] = wave[i];
    }
    NR30_REG = 0x80u;
    NR51_REG = music_output_enabled ? 0xffu : 0u;
    playing = 1u;
    play_step();
}

static void timer_tick(void) {
    uint16_t threshold;

    if (!playing) {
        return;
    }
    if (pulse1_ticks && !--pulse1_ticks) {
        NR12_REG = 0u;
    }
    if (pulse2_ticks && !--pulse2_ticks) {
        NR22_REG = 0u;
    }
    if (wave_ticks && !--wave_ticks) {
        NR32_REG = 0u;
#ifdef CANVAS_HAS_ALTERNATE_MUSIC
    } else if (current_track == MUSIC_TRACK_LOFI) {
        /* A soft attack, progressively quieter waveforms, and a gap
         * before the next chord. The pulse companion decays in hardware. */
        switch (wave_ticks) {
            case LOFI_KEY_GATE - 24u: NR32_REG = 0x60u; break;
            case LOFI_KEY_GATE - 58u: set_lofi_key_wave(lofi_keys_body, 0x60u); break;
            case LOFI_KEY_GATE - 110u: set_lofi_key_wave(lofi_keys_tail, 0x60u); break;
            case LOFI_KEY_GATE - 135u: set_lofi_key_wave(lofi_keys_last, 0x60u); break;
            default: break;
        }
#endif
    }
    if (noise_ticks && !--noise_ticks) {
        NR42_REG = 0u;
    }

    phase += phase_per_tick;
    threshold = (next_step & 1u) ? STEP_CLOCK + groove->swing : STEP_CLOCK - groove->swing;
    if (phase >= threshold) {
        phase -= threshold;

        /* Commit before the old score can play this downbeat. The first
         * chord of the next profile is triggered in this same interrupt. */
        if (!next_step && queued_bars && !queue_paused && !--queued_bars) {
            start_profile(&queued);
            transition_ready = 1u;
            return;
        }
        play_step();
    }
}

void music_init(void) {
    NR52_REG = 0x80u;
    NR50_REG = 0x55u;
    NR10_REG = 0u;
    silence_voices();

    CRITICAL {
        const uint8_t reload = (KEY1_REG & 0x80u) ? TIMER_RELOAD_FAST : TIMER_RELOAD_NORMAL;

        TAC_REG = TACF_STOP;
        TMA_REG = reload;
        TIMA_REG = reload;
        add_TIM(timer_tick);
        IF_REG &= (uint8_t)~TIM_IFLAG;
        IE_REG |= TIM_IFLAG;
        TAC_REG = TACF_START | TACF_4KHZ;
    }
}

void music_stop(void) {
    CRITICAL {
        queued_bars = 0u;
        transition_ready = 0u;
        playing = 0u;
        silence_voices();
    }
}

void music_play(const MusicProfile *profile) {
    music_play_track(profile, MUSIC_TRACK_GENERATED);
}

void music_play_track(const MusicProfile *profile, uint8_t track) {
    PreparedProfile prepared;
    prepare_profile(&prepared, profile, track);

    CRITICAL {
        queued_bars = 0u;
        transition_ready = 0u;
        start_profile(&prepared);
    }
}

void music_audition_track(const MusicProfile *profile, uint8_t track) {
    PreparedProfile prepared;
    prepare_profile(&prepared, profile, track);

    CRITICAL {
        start_profile(&prepared);
    }
}

void music_queue(const MusicProfile *profile) {
    music_queue_track(profile, MUSIC_TRACK_GENERATED, DEFAULT_QUEUE_BARS);
}

void music_queue_track(const MusicProfile *profile, uint8_t track, uint16_t bars) {
    PreparedProfile prepared;

    if (!bars) {
        music_queue_cancel();
        return;
    }
    prepare_profile(&prepared, profile, track);

    CRITICAL {
        if (!transition_ready) {
            queued = prepared;
            queued_bars = bars;
        }
    }
}

void music_queue_pause(uint8_t paused) {
    queue_paused = paused != 0u;
}

void music_queue_cancel(void) {
    CRITICAL {
        queued_bars = 0u;
    }
}

uint8_t music_take_transition(void) {
    uint8_t ready;

    CRITICAL {
        ready = transition_ready;
        transition_ready = 0u;
    }
    return ready;
}
