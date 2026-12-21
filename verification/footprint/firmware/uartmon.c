/*
 * uartmon: the footprint workload. A line-oriented UART command monitor with
 * interrupt-driven, ring-buffered UART traffic, a 1 kHz machine-timer tick, a
 * periodic sample log filled from the timer interrupt, and a GPIO heartbeat.
 *
 * Freestanding C: no libc and no libgcc. It is new local firmware written for
 * the footprint measurement; it is not one of the origin's boot or SoC test
 * images and is not part of the reused suite.
 */
#include <stdint.h>

#include "soc.h"

#define UARTMON_VERSION "uartmon 1 rv32imc"

#define TICK_CYCLES 50000u /* 1 ms at the 50 MHz target clock */
#define RX_RING_SIZE 64u   /* powers of two */
#define TX_RING_SIZE 128u
#define LINE_MAX 64u
#ifndef LOG_DEPTH
#define LOG_DEPTH 32u /* samples kept; a power of two */
#endif
#define SUM_MAX 8u

struct sample {
    uint32_t tick;
    uint16_t gpio_in;
    uint16_t rx_fill;
};

struct config {
    uint16_t heartbeat_ticks; /* GPIO bit 0 toggles every this many ticks */
    uint16_t sample_ticks;    /* one log entry every this many ticks */
};

struct stats {
    uint32_t rx_bytes;
    uint32_t tx_bytes;
    uint32_t rx_dropped;
    uint32_t uart_errors;
    uint32_t lines;
    uint32_t bad_lines;
};

/* Initialized state: lives in the data SRAM, loads from the instruction SRAM. */
static struct config cfg = {250u, 5u};
static uint16_t heartbeat_left = 250u;
static uint16_t sample_left = 5u;

/* Zero-initialized state. */
static volatile uint8_t rx_ring[RX_RING_SIZE];
static volatile uint8_t rx_head, rx_tail;
static volatile uint8_t tx_ring[TX_RING_SIZE];
static volatile uint8_t tx_head, tx_tail;
static struct sample sample_log[LOG_DEPTH];
static volatile uint32_t log_count;
static volatile uint32_t ticks;
static uint64_t deadline;
static struct stats stats;
static char line[LINE_MAX];
static uint8_t line_len;
static uint8_t line_overflow;

static inline void irq_off(void) { __asm__ volatile("csrci mstatus, 8"); }
static inline void irq_on(void) { __asm__ volatile("csrsi mstatus, 8"); }
static inline void idle(void) { __asm__ volatile("wfi"); }

/* ---- interrupt handlers ------------------------------------------------ */

__attribute__((interrupt("machine"))) void isr_timer(void)
{
    /* Re-arm with the write order the register map requires: LO = all ones,
     * then HI, then LO, so no intermediate value raises a spurious interrupt. */
    deadline += TICK_CYCLES;
    TIMER->mtimecmp_lo = 0xFFFFFFFFu;
    TIMER->mtimecmp_hi = (uint32_t)(deadline >> 32);
    TIMER->mtimecmp_lo = (uint32_t)deadline;

    uint32_t now = ticks + 1u;
    ticks = now;

    if (--sample_left == 0u) {
        sample_left = cfg.sample_ticks;
        struct sample *s = &sample_log[log_count & (LOG_DEPTH - 1u)];
        s->tick = now;
        s->gpio_in = (uint16_t)GPIO->in;
        s->rx_fill = (uint8_t)(rx_head - rx_tail) & (RX_RING_SIZE - 1u);
        log_count = log_count + 1u;
    }
    if (--heartbeat_left == 0u) {
        heartbeat_left = cfg.heartbeat_ticks;
        GPIO->out ^= 1u;
    }
}

__attribute__((interrupt("machine"))) void isr_uart(void)
{
    uint32_t st = UART->status;

    if (st & UART_ST_RX_VALID) {
        uint8_t c = (uint8_t)UART->data;
        uint8_t next = (uint8_t)(rx_head + 1u) & (RX_RING_SIZE - 1u);
        stats.rx_bytes++;
        if (next == rx_tail) {
            stats.rx_dropped++;
        } else {
            rx_ring[rx_head] = c;
            rx_head = next;
        }
    }
    if (st & (UART_ST_OVERRUN | UART_ST_FRAME_ERR)) {
        UART->status = st & (UART_ST_OVERRUN | UART_ST_FRAME_ERR);
        stats.uart_errors++;
    }
    if (!(st & UART_ST_TX_BUSY)) {
        if (tx_head == tx_tail) {
            UART->ctrl = UART_CTRL_RX_IE; /* nothing to send: mask TX */
        } else {
            UART->data = tx_ring[tx_tail];
            tx_tail = (uint8_t)(tx_tail + 1u) & (TX_RING_SIZE - 1u);
        }
    }
}

/* ---- buffered output ---------------------------------------------------- */

static void tx_put(char c)
{
    uint8_t next = (uint8_t)(tx_head + 1u) & (TX_RING_SIZE - 1u);
    while (next == tx_tail)
        idle(); /* ring full: sleep until the TX interrupt drains a byte */
    tx_ring[tx_head] = (uint8_t)c;
    tx_head = next;
    stats.tx_bytes++;
    UART->ctrl = UART_CTRL_RX_IE | UART_CTRL_TX_IE;
}

static void put_str(const char *s)
{
    while (*s)
        tx_put(*s++);
}

static void put_hex(uint32_t v, unsigned digits)
{
    while (digits--) {
        unsigned nib = (v >> (4u * digits)) & 0xFu;
        tx_put((char)(nib < 10u ? '0' + nib : 'a' + nib - 10u));
    }
}

static void put_dec(uint32_t v)
{
    char buf[10];
    unsigned n = 0;
    do {
        buf[n++] = (char)('0' + v % 10u);
        v /= 10u;
    } while (v);
    while (n)
        tx_put(buf[--n]);
}

static void put_field(const char *name, uint32_t v)
{
    put_str(name);
    put_dec(v);
}

static void tx_flush(void)
{
    while (tx_head != tx_tail)
        idle();
    while (UART->status & (UART_ST_TX_BUSY | UART_ST_TX_ACTIVE))
        ;
}

/* ---- parsing ------------------------------------------------------------ */

static const char *skip_spaces(const char *p)
{
    while (*p == ' ')
        p++;
    return p;
}

/* Parses an unsigned number in the given base; advances *pp past it. */
static int parse_u32(const char **pp, uint32_t *out, unsigned base)
{
    const char *p = skip_spaces(*pp);
    uint32_t v = 0;
    unsigned digits = 0;

    for (;; p++, digits++) {
        unsigned c = (unsigned char)*p, d;
        if (c >= '0' && c <= '9')
            d = c - '0';
        else if (c >= 'a' && c <= 'f')
            d = c - 'a' + 10u;
        else
            break;
        if (d >= base)
            break;
        v = v * base + d;
    }
    *pp = p;
    *out = v;
    return digits != 0u && (*p == ' ' || *p == '\0');
}

/* Matches a command word at *pp against the names in a "a\0b\0\0" list. */
static int match_word(const char **pp, const char *names)
{
    const char *p = *pp;
    int index = 0;

    while (*names) {
        const char *q = p;
        while (*names && *names == *q) {
            names++;
            q++;
        }
        if (*names == '\0' && (*q == ' ' || *q == '\0')) {
            *pp = skip_spaces(q);
            return index;
        }
        while (*names)
            names++;
        names++;
        index++;
    }
    return -1;
}

/* ---- commands ----------------------------------------------------------- */

static const uint32_t crc_nibble[16] = {
    0x00000000u, 0x1DB71064u, 0x3B6E20C8u, 0x26D930ACu,
    0x76DC4190u, 0x6B6B51F4u, 0x4DB26158u, 0x5005713Cu,
    0xEDB88320u, 0xF00F9344u, 0xD6D6A3E8u, 0xCB61B38Cu,
    0x9B64C2B0u, 0x86D3D2D4u, 0xA00AE278u, 0xBDBDF21Cu,
};

static uint32_t crc32(const char *s)
{
    uint32_t crc = 0xFFFFFFFFu;
    for (; *s; s++) {
        crc ^= (uint8_t)*s;
        crc = (crc >> 4) ^ crc_nibble[crc & 0xFu];
        crc = (crc >> 4) ^ crc_nibble[crc & 0xFu];
    }
    return ~crc;
}

static int cmd_sum(const char *arg)
{
    uint32_t v[SUM_MAX];
    uint32_t sum = 0, lo = 0xFFFFFFFFu, hi = 0;
    unsigned n = 0;

    while (*skip_spaces(arg)) {
        if (n == SUM_MAX || !parse_u32(&arg, &v[n], 10u))
            return 0;
        n++;
    }
    if (n == 0u)
        return 0;
    for (unsigned i = 0; i < n; i++) {
        sum += v[i];
        if (v[i] < lo)
            lo = v[i];
        if (v[i] > hi)
            hi = v[i];
    }
    put_field("n=", n);
    put_field(" sum=", sum);
    put_field(" min=", lo);
    put_field(" max=", hi);
    put_field(" avg=", sum / n);
    return 1;
}

static int cmd_gpio(const char *arg)
{
    uint32_t v;

    if (*arg) {
        if (!parse_u32(&arg, &v, 16u) || *arg)
            return 0;
        /* Bit 0 belongs to the timer interrupt's heartbeat. */
        irq_off();
        GPIO->out = (GPIO->out & 1u) | (v & 0xFEu);
        irq_on();
    }
    put_str("out=");
    put_hex(GPIO->out, 4u);
    put_str(" in=");
    put_hex(GPIO->in, 4u);
    return 1;
}

static int cmd_wait(const char *arg)
{
    uint32_t n;

    if (!parse_u32(&arg, &n, 10u) || *arg || n > 1000u)
        return 0;
    uint32_t start = ticks;
    while (ticks - start < n)
        idle();
    put_str("ok");
    return 1;
}

static int cmd_log(void)
{
    irq_off();
    uint32_t count = log_count;
    struct sample last = sample_log[(count - 1u) & (LOG_DEPTH - 1u)];
    uint32_t prev = sample_log[(count - 2u) & (LOG_DEPTH - 1u)].tick;
    irq_on();

    put_field("log n=", count);
    if (count >= 2u) {
        put_field(" dt=", last.tick - prev);
        put_str(" in=");
        put_hex(last.gpio_in, 4u);
        put_field(" fill=", last.rx_fill);
    }
    return 1;
}

static int cmd_set(const char *arg)
{
    uint32_t v;
    int which = match_word(&arg, "hb\0smp\0");

    if (which < 0 || !parse_u32(&arg, &v, 10u) || *arg || v == 0u || v > 0xFFFFu)
        return 0;
    irq_off();
    if (which == 0) {
        cfg.heartbeat_ticks = (uint16_t)v;
        heartbeat_left = (uint16_t)v;
    } else {
        cfg.sample_ticks = (uint16_t)v;
        sample_left = (uint16_t)v;
    }
    irq_on();
    put_str("ok");
    return 1;
}

static void cmd_quit(void)
{
    put_field("rx=", stats.rx_bytes);
    put_field(" tx=", stats.tx_bytes);
    put_field(" drop=", stats.rx_dropped);
    put_field(" err=", stats.uart_errors);
    put_field(" lines=", stats.lines);
    put_field(" bad=", stats.bad_lines);
    put_field("\nticks=", ticks);
    put_str("\nbye\n");
}

enum { CMD_VER, CMD_ECHO, CMD_CRC, CMD_SUM, CMD_GPIO, CMD_UP, CMD_WAIT, CMD_LOG, CMD_SET, CMD_QUIT };

/* Runs one command line. Returns nonzero when the session is over. */
static int execute(const char *p)
{
    int ok = 1;

    p = skip_spaces(p);
    if (*p == '\0')
        return 0;
    stats.lines++;
    switch (match_word(&p, "ver\0echo\0crc\0sum\0gpio\0up\0wait\0log\0set\0quit\0")) {
    case CMD_VER:
        put_str(UARTMON_VERSION);
        break;
    case CMD_ECHO:
        put_str(p);
        break;
    case CMD_CRC:
        put_hex(crc32(p), 8u);
        break;
    case CMD_SUM:
        ok = cmd_sum(p);
        break;
    case CMD_GPIO:
        ok = cmd_gpio(p);
        break;
    case CMD_UP:
        put_field("up ", ticks);
        break;
    case CMD_WAIT:
        ok = cmd_wait(p);
        break;
    case CMD_LOG:
        ok = cmd_log();
        break;
    case CMD_SET:
        ok = cmd_set(p);
        break;
    case CMD_QUIT:
        cmd_quit();
        return 1;
    default:
        ok = 0;
        break;
    }
    if (!ok) {
        stats.bad_lines++;
        put_str("err");
    }
    tx_put('\n');
    return 0;
}

/* Feeds one received byte to the line editor. Returns nonzero at session end. */
static int feed(char c)
{
    if (c == '\r')
        return 0;
    if (c != '\n') {
        if (line_len < LINE_MAX - 1u)
            line[line_len++] = c;
        else
            line_overflow = 1;
        return 0;
    }
    line[line_len] = '\0';
    line_len = 0;
    if (line_overflow) {
        line_overflow = 0;
        stats.lines++;
        stats.bad_lines++;
        put_str("err long\n");
    } else if (execute(line)) {
        return 1;
    }
    put_str("> ");
    return 0;
}

int main(void)
{
    GPIO->dir = 0x00FFu;

    /* First tick one period from now. mtime is read HI, LO, HI. */
    uint32_t hi, lo;
    do {
        hi = TIMER->mtime_hi;
        lo = TIMER->mtime_lo;
    } while (hi != TIMER->mtime_hi);
    deadline = (((uint64_t)hi << 32) | lo) + TICK_CYCLES;
    TIMER->mtimecmp_lo = 0xFFFFFFFFu;
    TIMER->mtimecmp_hi = (uint32_t)(deadline >> 32);
    TIMER->mtimecmp_lo = (uint32_t)deadline;

    /* UART keeps its reset divisor: 115200 baud at 50 MHz. */
    UART->ctrl = UART_CTRL_RX_IE;
    __asm__ volatile("csrw mie, %0" : : "r"(MIE_MTIE | MIE_UART));
    irq_on();

    put_str(UARTMON_VERSION "\n> ");
    for (;;) {
        if (rx_head == rx_tail) {
            /* A byte that lands between the test and the wfi waits for the
             * next interrupt, at most one tick away. */
            idle();
            continue;
        }
        char c = (char)rx_ring[rx_tail];
        rx_tail = (uint8_t)(rx_tail + 1u) & (RX_RING_SIZE - 1u);
        if (feed(c))
            break;
    }

    tx_flush();
    irq_off();
    return 0;
}
