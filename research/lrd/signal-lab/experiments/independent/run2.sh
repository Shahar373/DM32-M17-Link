(../py alt.py 22,24 10 >alt.log 2>&1; ../py sens.py s700.json 700 12 22 > s700.log 2>&1) &
../py sens.py s0.json 0 14 20,22,24 > s0.log 2>&1 &
wait; echo ok >done
