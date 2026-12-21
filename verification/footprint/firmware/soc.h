/*
 * Addresses and register maps of the proposed SG13G2 SoC, as read from
 * spec/soc.md at PR #9 head 39e93f85d59cb97b48c39233f0c9aba31ef9dc13
 * (Status: proposed, not ratified). If the map changes, this file and
 * harness/memmap.py change together and a new footprint record is appended.
 */
#ifndef FOOTPRINT_SOC_H
#define FOOTPRINT_SOC_H

#include <stdint.h>

#define ISRAM_BASE 0x10000000u /* instruction SRAM, 4 KiB */
#define DSRAM_BASE 0x20000000u /* data SRAM, 4 KiB */
#define UART_BASE  0x40000000u /* peripheral page 0 */
#define GPIO_BASE  0x40001000u /* peripheral page 1 */
#define TIMER_BASE 0x40002000u /* peripheral page 2 */

struct uart_regs {
    volatile uint32_t data;   /* 0x00 write: TX, read: RX (clears RX_VALID) */
    volatile uint32_t status; /* 0x04 */
    volatile uint32_t ctrl;   /* 0x08 */
    volatile uint32_t div;    /* 0x0C bit period = DIV + 1 clocks */
};
#define UART_ST_TX_BUSY   (1u << 0) /* holding register full */
#define UART_ST_RX_VALID  (1u << 1)
#define UART_ST_OVERRUN   (1u << 2) /* write 1 to clear */
#define UART_ST_FRAME_ERR (1u << 3) /* write 1 to clear */
#define UART_ST_TX_ACTIVE (1u << 4) /* shifter busy */
#define UART_CTRL_TX_IE   (1u << 0)
#define UART_CTRL_RX_IE   (1u << 1)

struct gpio_regs {
    volatile uint32_t out;      /* 0x00 */
    volatile uint32_t dir;      /* 0x04 1 = output */
    volatile uint32_t in;       /* 0x08 */
    volatile uint32_t irq_en;   /* 0x0C */
    volatile uint32_t irq_pend; /* 0x10 */
};

struct timer_regs {
    volatile uint32_t mtime_lo;    /* 0x00 increments every clock */
    volatile uint32_t mtime_hi;    /* 0x04 */
    volatile uint32_t mtimecmp_lo; /* 0x08 */
    volatile uint32_t mtimecmp_hi; /* 0x0C */
};

#define UART  ((struct uart_regs *)UART_BASE)
#define GPIO  ((struct gpio_regs *)GPIO_BASE)
#define TIMER ((struct timer_regs *)TIMER_BASE)

/* Interrupt causes (mtvec base + 4 * cause), from the interrupt map. */
#define IRQ_CAUSE_TIMER 7u  /* irq_timer_i */
#define IRQ_CAUSE_UART  16u /* irq_fast_i[0] */

#define MSTATUS_MIE (1u << 3)
#define MIE_MTIE    (1u << IRQ_CAUSE_TIMER)
#define MIE_UART    (1u << IRQ_CAUSE_UART)

#endif
