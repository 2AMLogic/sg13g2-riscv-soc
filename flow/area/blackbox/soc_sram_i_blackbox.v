// Black box for the SRAM wrapper, for the area study only (flow/area/README.md).
//
// Same module name, parameters and ports as the origin's `rtl/soc_sram_i` at
// 2AMLogic/sky130-riscv-soc e0a4e189e3d26ce9c7d640c071e139653820e2ab, read
// from that file's header. The study maps the SoC with the wrapper left as a
// black box, so no memory array is inferred in an SRAM's place and none of
// the wrapper's own logic is counted.
//
// This is not the SRAM seam. The seam (`rtl/soc_sram_i.sv`, the bank array
// behind it and the macro's black-box declaration) is local RTL that issue #3
// writes; nothing here is reused for it.
(* blackbox *)
module soc_sram_i #(
    parameter AW = 11,
    parameter USE_PORT1 = 1'b1
) (
    input  wire        clk0,
    input  wire        csb0,
    input  wire        web0,
    input  wire [3:0]  wmask0,
    input  wire [AW-1:0] addr0,
    input  wire [31:0] din0,
    output wire [31:0] dout0,
    input  wire        clk1,
    input  wire        csb1,
    input  wire [AW-1:0] addr1,
    output wire [31:0] dout1
);
endmodule
