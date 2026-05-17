#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cassert>
#include <vector>
#include <algorithm>
#include <chrono>
#include <fstream>
#include <iostream>
#include <string>
#include <sstream>
#include <cmath>
#include <cstdint>
#include <climits>

using namespace std;

typedef int Var;
typedef int Lit;

const Lit lit_Undef = -1;
const Var var_Undef = -1;

inline Lit mkLit(Var v, bool sign) { return v + v + (int)sign; }
inline Var var(Lit p) { return p >> 1; }
inline bool sign(Lit p) { return p & 1; }
inline Lit neg(Lit p) { return p ^ 1; }

inline int toInt(Lit p) { return sign(p) ? -(var(p)+1) : (var(p)+1); }

enum LBool { L_True = 0, L_False = 1, L_Undef = 2 };

struct Clause {
    int sz;
    bool learnt;
    double activity;
    Lit data[0];
    Lit& operator[](int i) { return data[i]; }
    const Lit& operator[](int i) const { return data[i]; }
};

static Clause* Clause_alloc(const vector<Lit>& ps, bool learnt) {
    Clause* c = (Clause*)malloc(sizeof(Clause) + ps.size() * sizeof(Lit));
    c->sz = (int)ps.size();
    c->learnt = learnt;
    c->activity = 0;
    for (int i = 0; i < c->sz; i++) c->data[i] = ps[i];
    return c;
}

struct Watcher {
    Clause* clause;
    Lit blocker;
    Watcher(Clause* c, Lit b) : clause(c), blocker(b) {}
};

struct Solver {
    int nVars;
    vector<LBool> assigns;
    vector<Lit> trail;
    vector<int> trail_lim;
    vector<int> level;
    vector<Clause*> reason;
    vector<double> activity;
    vector<bool> polarity;
    vector<bool> decision_var;
    int qhead;

    vector<Clause*> clauses;
    vector<Clause*> learnts;
    vector<vector<Watcher>> watches;

    double var_inc, var_decay;
    double cla_inc, cla_decay;

    int nDecisions, nPropagations, nConflicts;

    chrono::time_point<chrono::steady_clock> startTime;
    double timeLimit;
    bool ok;

    Solver() : nVars(0), qhead(0),
               var_inc(1.0), var_decay(0.95),
               cla_inc(1.0), cla_decay(0.999),
               nDecisions(0), nPropagations(0), nConflicts(0),
               timeLimit(60.0), ok(true) {}

    ~Solver() {
        for (auto c : clauses) free(c);
        for (auto c : learnts) free(c);
    }

    void newVar() {
        int v = nVars++;
        assigns.push_back(L_Undef);
        level.push_back(-1);
        reason.push_back(nullptr);
        activity.push_back(0.0);
        polarity.push_back(false);
        decision_var.push_back(true);
        watches.push_back(vector<Watcher>());
        watches.push_back(vector<Watcher>());
    }

    LBool value(Lit p) const {
        LBool v = assigns[var(p)];
        if (v == L_Undef) return L_Undef;
        return sign(p) ? (v == L_True ? L_False : L_True) : v;
    }

    int decisionLevel() const { return (int)trail_lim.size(); }

    void uncheckedEnqueue(Lit p, Clause* from = nullptr) {
        assigns[var(p)] = sign(p) ? L_False : L_True;
        level[var(p)] = decisionLevel();
        reason[var(p)] = from;
        trail.push_back(p);
    }

    void attachClause(Clause* cr) {
        watches[~cr->data[0]].push_back(Watcher(cr, cr->data[1]));
        watches[~cr->data[1]].push_back(Watcher(cr, cr->data[0]));
    }

    void detachClause(Clause* cr) {
        removeWatcher(watches[~cr->data[0]], cr);
        removeWatcher(watches[~cr->data[1]], cr);
    }

    void removeWatcher(vector<Watcher>& ws, Clause* cr) {
        if (ws.empty()) return;
        int j = 0;
        for (int i = 0; i < (int)ws.size(); i++) {
            if (ws[i].clause != cr) ws[j++] = ws[i];
        }
        ws.resize(j);
    }

    Clause* propagate() {
        Clause* confl = nullptr;
        while (qhead < (int)trail.size()) {
            Lit p = trail[qhead++];
            nPropagations++;
            vector<Watcher>& ws = watches[p];
            int i = 0, j = 0;
            int sz = (int)ws.size();
            for (; i < sz; i++) {
                Watcher& w = ws[i];
                Lit blocker = w.blocker;
                if (value(blocker) == L_True) {
                    ws[j++] = w;
                    continue;
                }
                Clause* cr = w.clause;
                Lit first = cr->data[0];
                if (first != ~p) {
                    cr->data[0] = cr->data[1];
                    cr->data[1] = first;
                }
                first = cr->data[0];
                if (first != ~p) {
                    cr->data[0] = cr->data[1];
                    cr->data[1] = first;
                    first = cr->data[0];
                }

                if (value(first) == L_True) {
                    ws[j++] = Watcher(cr, first);
                    continue;
                }

                bool found = false;
                for (int k = 2; k < cr->sz; k++) {
                    if (value(cr->data[k]) != L_False) {
                        Lit saved = cr->data[1];
                        cr->data[1] = cr->data[k];
                        cr->data[k] = saved;
                        watches[~cr->data[1]].push_back(Watcher(cr, first));
                        found = true;
                        break;
                    }
                }
                if (found) continue;

                ws[j++] = w;

                if (value(first) == L_Undef) {
                    uncheckedEnqueue(first, cr);
                } else {
                    confl = cr;
                    qhead = (int)trail.size();
                    for (; i < sz; i++) ws[j++] = ws[i];
                    break;
                }
            }
            ws.resize(j);
        }
        return confl;
    }

    void analyze(Clause* confl, vector<Lit>& out_learnt, int& out_btlevel) {
        vector<bool> seen(nVars, false);
        int counter = 0;
        Lit p = lit_Undef;
        int index = (int)trail.size() - 1;
        out_btlevel = 0;
        out_learnt.clear();
        out_learnt.push_back(lit_Undef);

        do {
            assert(confl != nullptr);
            Clause& c = *confl;
            int start = (p == lit_Undef) ? 0 : 1;
            for (int i = start; i < c.sz; i++) {
                Lit q = c.data[i];
                if (var(q) != var(p) && !seen[var(q)]) {
                    seen[var(q)] = true;
                    if (level[var(q)] == decisionLevel()) {
                        counter++;
                    } else if (level[var(q)] > 0) {
                        out_learnt.push_back(q);
                        out_btlevel = max(out_btlevel, level[var(q)]);
                    }
                }
            }

            while (index >= 0 && !seen[var(trail[index])]) index--;
            assert(index >= 0);
            p = trail[index--];
            confl = reason[var(p)];
            seen[var(p)] = false;
            counter--;
        } while (counter > 0);

        out_learnt[0] = ~p;

        if ((int)out_learnt.size() > 1) {
            int max_i = 1;
            for (int i = 2; i < (int)out_learnt.size(); i++) {
                if (level[var(out_learnt[i])] > level[var(out_learnt[max_i])])
                    max_i = i;
            }
            swap(out_learnt[1], out_learnt[max_i]);
        }
    }

    void varBumpActivity(Var v) {
        activity[v] += var_inc;
        if (activity[v] > 1e100) {
            for (int i = 0; i < nVars; i++) activity[i] *= 1e-100;
            var_inc *= 1e-100;
        }
    }

    void claBumpActivity(Clause* c) {
        c->activity += cla_inc;
        if (c->activity > 1e20) {
            for (auto cl : learnts) cl->activity *= 1e-20;
            cla_inc *= 1e-20;
        }
    }

    Clause* learnClause(vector<Lit>& learnt) {
        for (int i = 0; i < (int)learnt.size(); i++)
            varBumpActivity(var(learnt[i]));

        if (learnt.size() == 1) {
            uncheckedEnqueue(learnt[0]);
            return nullptr;
        }

        Clause* cr = Clause_alloc(learnt, true);
        claBumpActivity(cr);
        learnts.push_back(cr);
        attachClause(cr);
        uncheckedEnqueue(learnt[0], cr);
        return cr;
    }

    Lit pickBranchLit() {
        Var best = var_Undef;
        double best_act = -1.0;
        for (Var v = 0; v < nVars; v++) {
            if (assigns[v] == L_Undef && decision_var[v]) {
                if (best == var_Undef || activity[v] > best_act) {
                    best_act = activity[v];
                    best = v;
                }
            }
        }
        if (best == var_Undef) return lit_Undef;
        return mkLit(best, polarity[best]);
    }

    void backtrack(int lvl) {
        while ((int)trail.size() > trail_lim[lvl]) {
            Lit p = trail.back();
            trail.pop_back();
            assigns[var(p)] = L_Undef;
            polarity[var(p)] = sign(p);
        }
        qhead = (int)trail.size();
        trail_lim.resize(lvl);
    }

    double luby(double y, int x) {
        int size = 1, seq = 0;
        while (size < x + 1) { seq++; size = 2 * size + 1; }
        while (size - 1 != x) { size = (size - 1) >> 1; seq--; x = x % size; }
        return pow(y, seq);
    }

    bool isLocked(Clause* c) const {
        return reason[var(c->data[0])] == c && value(c->data[0]) == L_True;
    }

    void reduceDB() {
        int n = (int)learnts.size();
        sort(learnts.begin(), learnts.end(), [](Clause* a, Clause* b) {
            return a->activity < b->activity;
        });
        int removed = 0;
        for (int i = 0; i < n / 2; i++) {
            Clause* c = learnts[i];
            if (c->sz > 2 && !isLocked(c)) {
                detachClause(c);
                free(c);
                learnts[i] = nullptr;
                removed++;
            }
        }
        int j = 0;
        for (int i = 0; i < n; i++) {
            if (learnts[i] != nullptr) learnts[j++] = learnts[i];
        }
        learnts.resize(j);
    }

    bool solve() {
        startTime = chrono::steady_clock::now();
        if (!ok) return false;

        for (auto c : clauses) {
            if (c->sz == 0) { ok = false; return false; }
            if (c->sz == 1) {
                if (value(c->data[0]) == L_False) { ok = false; return false; }
                if (value(c->data[0]) == L_Undef) uncheckedEnqueue(c->data[0]);
            }
        }

        Clause* confl = propagate();
        if (confl) { ok = false; return false; }

        int restart_base = 100;
        int conflicts_until_restart = restart_base;
        int restart_count = 0;

        while (true) {
            auto now = chrono::steady_clock::now();
            double elapsed = chrono::duration<double>(now - startTime).count();
            if (elapsed > timeLimit) return false;

            confl = propagate();
            if (confl) {
                nConflicts++;
                if (decisionLevel() == 0) { ok = false; return false; }

                vector<Lit> learnt;
                int btlevel;
                analyze(confl, learnt, btlevel);
                backtrack(btlevel);
                learnClause(learnt);

                var_inc /= var_decay;
                cla_inc /= cla_decay;

                if (nConflicts >= conflicts_until_restart) {
                    restart_count++;
                    conflicts_until_restart = nConflicts + restart_base * (int)luby(2.0, restart_count);
                    backtrack(0);
                }

                if (nConflicts % 8000 == 0 && !learnts.empty()) {
                    reduceDB();
                }
            } else {
                if ((int)trail.size() == nVars) return true;

                if (nConflicts >= conflicts_until_restart) {
                    restart_count++;
                    conflicts_until_restart = nConflicts + restart_base * (int)luby(2.0, restart_count);
                    backtrack(0);
                    continue;
                }

                Lit next = pickBranchLit();
                if (next == lit_Undef) return true;

                nDecisions++;
                trail_lim.push_back((int)trail.size());
                uncheckedEnqueue(next);
            }
        }
    }

    void printModel() {
        printf("v ");
        for (Var v = 0; v < nVars; v++) {
            if (assigns[v] == L_True) printf("%d ", v + 1);
            else if (assigns[v] == L_False) printf("%d ", -(v + 1));
        }
        printf("0\n");
    }
};

Solver* parseDIMACS(const char* filename) {
    ifstream in(filename);
    if (!in.is_open()) {
        fprintf(stderr, "Cannot open file: %s\n", filename);
        return nullptr;
    }

    Solver* s = new Solver();
    string line;
    vector<vector<Lit>> tmpClauses;

    while (getline(in, line)) {
        if (line.empty() || line[0] == 'c') continue;
        if (line[0] == 'p') {
            istringstream iss(line);
            string p, cnf;
            int nvars, nclauses;
            iss >> p >> cnf >> nvars >> nclauses;
            for (int i = 0; i < nvars; i++) s->newVar();
            continue;
        }

        istringstream iss(line);
        int lit;
        vector<Lit> clause;
        while (iss >> lit) {
            if (lit == 0) break;
            Var v = abs(lit) - 1;
            clause.push_back(mkLit(v, lit < 0));
        }
        if (!clause.empty()) tmpClauses.push_back(clause);
    }

    for (auto& cl : tmpClauses) {
        sort(cl.begin(), cl.end());
        cl.erase(unique(cl.begin(), cl.end()), cl.end());

        bool taut = false;
        for (int i = 1; i < (int)cl.size(); i++) {
            if (cl[i] == ~cl[i-1]) { taut = true; break; }
        }
        if (taut) continue;

        bool sat = false;
        for (Lit l : cl) {
            if (s->value(l) == L_True) { sat = true; break; }
        }
        if (sat) continue;

        vector<Lit> simplified;
        for (Lit l : cl) {
            if (s->value(l) != L_False) simplified.push_back(l);
        }

        if (simplified.empty()) { s->ok = false; }
        else if (simplified.size() == 1) {
            if (s->value(simplified[0]) == L_False) s->ok = false;
            else s->uncheckedEnqueue(simplified[0]);
        } else {
            Clause* c = Clause_alloc(simplified, false);
            s->clauses.push_back(c);
            s->attachClause(c);
        }
    }

    return s;
}

int main(int argc, char** argv) {
    if (argc < 2) {
        fprintf(stderr, "Usage: %s <input.cnf>\n", argv[0]);
        return 1;
    }

    Solver* solver = parseDIMACS(argv[1]);
    if (!solver) return 1;

    auto start = chrono::steady_clock::now();
    bool result = solver->solve();
    auto end = chrono::steady_clock::now();
    double elapsed = chrono::duration<double>(end - start).count();

    if (!solver->ok) {
        printf("s UNSATISFIABLE\n");
    } else if (result) {
        printf("s SATISFIABLE\n");
        solver->printModel();
    } else {
        printf("s UNKNOWN\n");
    }

    fprintf(stderr, "c Time: %.3f s\n", elapsed);
    fprintf(stderr, "c Decisions: %d\n", solver->nDecisions);
    fprintf(stderr, "c Propagations: %d\n", solver->nPropagations);
    fprintf(stderr, "c Conflicts: %d\n", solver->nConflicts);
    fprintf(stderr, "c Learnt clauses: %d\n", (int)solver->learnts.size());

    delete solver;
    return 0;
}
