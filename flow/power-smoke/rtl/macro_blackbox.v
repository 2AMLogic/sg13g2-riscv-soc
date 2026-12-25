// Port list of the pinned 2AMLogic/sg13g2-sram `sram_256x32` macro LEF
// (MACRO `macro`). Black box for synthesis; no behaviour. The supply pins are
// connected by the power grid, not by the netlist.
(* blackbox *)
module macro (
    input  wire        CLK,
    input  wire        CEN,
    input  wire        WEN,
    input  wire        GWEN,
    input  wire [7:0]  A,
    input  wire [31:0] D,
    output wire [31:0] Q
);
endmodule
