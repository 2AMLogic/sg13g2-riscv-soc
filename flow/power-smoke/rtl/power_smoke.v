// FLOW TEST FIXTURE -- NOT DESIGN.
// A few registers around one SRAM macro, so that place-and-route has standard
// cells to power and signals to route to the macro. It is not the SoC's SRAM
// wrapper (rtl/soc_sram_i.sv) and decides nothing about it.
module power_smoke (
    input  wire       clk,
    input  wire       cen,
    input  wire       wen,
    input  wire       gwen,
    input  wire [7:0] addr,
    input  wire [7:0] din,
    output reg  [7:0] dout
);
    reg       cen_r, wen_r, gwen_r;
    reg [7:0] addr_r, din_r;
    wire [31:0] q;

    always @(posedge clk) begin
        cen_r  <= cen;
        wen_r  <= wen;
        gwen_r <= gwen;
        addr_r <= addr;
        din_r  <= din;
        dout   <= q[7:0] ^ q[15:8] ^ q[23:16] ^ q[31:24];
    end

    macro u_sram (
        .CLK(clk), .CEN(cen_r), .WEN(wen_r), .GWEN(gwen_r),
        .A(addr_r), .D({4{din_r}}), .Q(q)
    );
endmodule
