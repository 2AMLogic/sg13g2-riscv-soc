// Black box for the sky130 SRAM macro the origin's wrapper instantiates, for
// the area study only (flow/area/README.md).
//
// The wrapper stand-in measurement maps the origin's own `soc_sram_i` in its
// `SOC_SRAM_MACRO` build to sg13g2_stdcell, to size the glue a four-bank
// single-port wrapper needs. That build instantiates
// `sky130_sram_2kbyte_1rw1r_32x512_8` once per bank. The ports are the eleven
// the origin's wrapper connects at
// 2AMLogic/sky130-riscv-soc e0a4e189e3d26ce9c7d640c071e139653820e2ab
// (`rtl/soc_sram_i.sv`, instance `u_macro`). The macro itself is a black box
// and is not this repo's macro: the real macro is `sg13g2-sram`.
(* blackbox *)
module sky130_sram_2kbyte_1rw1r_32x512_8 (
    input  wire        clk0,
    input  wire        csb0,
    input  wire        web0,
    input  wire [3:0]  wmask0,
    input  wire [8:0]  addr0,
    input  wire [31:0] din0,
    output wire [31:0] dout0,
    input  wire        clk1,
    input  wire        csb1,
    input  wire [8:0]  addr1,
    output wire [31:0] dout1
);
endmodule
