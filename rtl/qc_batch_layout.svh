function automatic integer qc_batch_start(input integer index);
    case(index)
        0: qc_batch_start=0;
        1: qc_batch_start=0;
        2: qc_batch_start=7;
        3: qc_batch_start=9;
        4: qc_batch_start=0;
        5: qc_batch_start=0;
        6: qc_batch_start=8;
        7: qc_batch_start=8;
        8: qc_batch_start=8;
        9: qc_batch_start=9;
        10: qc_batch_start=15;
        11: qc_batch_start=0;
        12: qc_batch_start=0;
        13: qc_batch_start=0;
        14: qc_batch_start=0;
        15: qc_batch_start=18;
        16: qc_batch_start=18;
        17: qc_batch_start=0;
        18: qc_batch_start=1;
        19: qc_batch_start=1;
        20: qc_batch_start=1;
        21: qc_batch_start=24;
        22: qc_batch_start=24;
        23: qc_batch_start=0;
        24: qc_batch_start=10;
        25: qc_batch_start=0;
        26: qc_batch_start=0;
        27: qc_batch_start=5;
        28: qc_batch_start=10;
        default: qc_batch_start=0;
    endcase
endfunction
function automatic integer qc_batch_ultra(input integer index);
    case(index)
        0: qc_batch_ultra=0;
        1: qc_batch_ultra=0;
        2: qc_batch_ultra=0;
        3: qc_batch_ultra=0;
        4: qc_batch_ultra=0;
        5: qc_batch_ultra=0;
        6: qc_batch_ultra=0;
        7: qc_batch_ultra=0;
        8: qc_batch_ultra=0;
        9: qc_batch_ultra=0;
        10: qc_batch_ultra=0;
        11: qc_batch_ultra=0;
        12: qc_batch_ultra=0;
        13: qc_batch_ultra=0;
        14: qc_batch_ultra=0;
        15: qc_batch_ultra=22;
        16: qc_batch_ultra=22;
        17: qc_batch_ultra=22;
        18: qc_batch_ultra=22;
        19: qc_batch_ultra=22;
        20: qc_batch_ultra=0;
        21: qc_batch_ultra=7;
        22: qc_batch_ultra=0;
        23: qc_batch_ultra=0;
        24: qc_batch_ultra=0;
        25: qc_batch_ultra=0;
        26: qc_batch_ultra=0;
        27: qc_batch_ultra=0;
        28: qc_batch_ultra=0;
        29: qc_batch_ultra=147;
        default: qc_batch_ultra=0;
    endcase
endfunction
