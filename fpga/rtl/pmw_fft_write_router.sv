// Route four writes to four dual-port banks. Flag a third write or same-row collision.
module pmw_fft_write_router #(parameter integer AW=7,DW=48)(
    input wire [3:0] valid,
    input wire [7:0] banks,
    input wire [4*AW-1:0] rows,
    input wire [4*DW-1:0] data,
    output reg [7:0] enables,
    output reg [8*AW-1:0] addresses,
    output reg [8*DW-1:0] values,
    output reg conflict
);
    integer i,b,p;
    always @* begin
        enables=0;addresses=0;values=0;conflict=0;b=0;p=0;
        for(i=0;i<4;i=i+1) if(valid[i]) begin
            b=banks[i*2+:2];p=2*b;
            if(enables[p]) begin
                if(addresses[p*AW+:AW]==rows[i*AW+:AW]) conflict=1;
                p=p+1;
            end
            if(enables[p]) conflict=1;
            else begin
                enables[p]=1;
                addresses[p*AW+:AW]=rows[i*AW+:AW];
                values[p*DW+:DW]=data[i*DW+:DW];
            end
        end
        if(conflict) enables=0;
    end
endmodule

// Parallel Standard selector. Fixed-index one-hot requests preserve ascending
// lane priority. A bank-local collision suppresses writes on all four banks.
module pmw_fft_write_router_parallel #(parameter integer AW=7,DW=48)(
    input wire [3:0] valid,
    input wire [7:0] banks,
    input wire [4*AW-1:0] rows,
    input wire [4*DW-1:0] data,
    output wire [7:0] enables,
    output wire [8*AW-1:0] addresses,
    output wire [8*DW-1:0] values,
    output wire conflict
);
    wire [3:0] bank_conflict;
    wire [7:0] pending;
    assign conflict=|bank_conflict;
    assign enables=pending&{8{!conflict}};
    genvar b,i;
    generate for(b=0;b<4;b=b+1) begin: bank_select
        wire [3:0] hit,first,second;
        wire [3:0] coll;
        wire [AW-1:0] row[0:3];
        wire [DW-1:0] word[0:3];
        localparam [1:0] BANK_ID=b;
        for(i=0;i<4;i=i+1) begin: lane
            assign hit[i]=valid[i]&&banks[2*i+:2]==BANK_ID;
            assign row[i]=rows[AW*i+:AW];
            assign word[i]=data[DW*i+:DW];
        end
        wire pair01=hit[0]&&hit[1];
        wire pair02=hit[0]&&hit[2];
        wire pair12=hit[1]&&hit[2];
        wire first_three_pair=pair01||pair02||pair12;
        assign first={hit[3]&&!(|hit[2:0]),hit[2]&&!(|hit[1:0]),
                      hit[1]&&!hit[0],hit[0]};
        assign second={hit[3]&&(|hit[2:0])&&!first_three_pair,
                       hit[2]&&(hit[0]^hit[1]),pair01,1'b0};
        assign coll[0]=pair01&&(row[0]==row[1]) ||
                       pair02&&(row[0]==row[2]) ||
                       pair12&&(row[1]==row[2]);
        assign coll[1]=hit[3]&&(hit[0]&&(row[0]==row[3]) ||
                                hit[1]&&(row[1]==row[3]) ||
                                hit[2]&&(row[2]==row[3]));
        assign coll[2]=pair01&&hit[2];
        assign coll[3]=first_three_pair&&hit[3];
        assign bank_conflict[b]=|coll;
        assign pending[2*b+:2]={|second,|first};
        assign addresses[2*b*AW+:AW]=(row[0]&{AW{first[0]}}) |
                                       (row[1]&{AW{first[1]}}) |
                                       (row[2]&{AW{first[2]}}) |
                                       (row[3]&{AW{first[3]}});
        assign addresses[(2*b+1)*AW+:AW]=(row[1]&{AW{second[1]}}) |
                                           (row[2]&{AW{second[2]}}) |
                                           (row[3]&{AW{second[3]}});
        assign values[2*b*DW+:DW]=(word[0]&{DW{first[0]}}) |
                                   (word[1]&{DW{first[1]}}) |
                                   (word[2]&{DW{first[2]}}) |
                                   (word[3]&{DW{first[3]}});
        assign values[(2*b+1)*DW+:DW]=(word[1]&{DW{second[1]}}) |
                                       (word[2]&{DW{second[2]}}) |
                                       (word[3]&{DW{second[3]}});
    end endgenerate
endmodule
