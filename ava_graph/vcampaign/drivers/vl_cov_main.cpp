// main() for a Verilator --coverage build (Day 18).
//
// Verilator 5.020's generated --main never writes the coverage database, so a
// coverage build links this file instead (verilator --cc --exe --build --prefix Vtb).
// It runs the model exactly like the generated main, then writes coverage.dat in
// the working directory.  The model class is Vtb because the build passes --prefix Vtb.
#include "verilated.h"
#include "verilated_cov.h"
#include "Vtb.h"

#include <memory>

int main(int argc, char** argv, char**) {
    Verilated::debug(0);
    const std::unique_ptr<VerilatedContext> contextp{new VerilatedContext};
    contextp->commandArgs(argc, argv);
    const std::unique_ptr<Vtb> topp{new Vtb{contextp.get()}};
    while (!contextp->gotFinish()) {
        topp->eval();
        if (!topp->eventsPending()) break;
        contextp->time(topp->nextTimeSlot());
    }
    topp->final();
    contextp->coveragep()->write("coverage.dat");
    return 0;
}
