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

const Var var_Undef = -1;
const Lit lit_Undef = -2;

inline Lit mkLit(Var v, int s) { return v + v + (s & 1); }
inline Var var(Lit p) { return p >> 1; }
inline int sign(Lit p) { return p & 1; }
inline Lit neg(Lit p) { return p ^ 1; }

const int L_TRUE = 0;
const int L_FALSE = 1;
const int L_UNDEF = 2;

struct Clause {
    uint32_t size;
    uint32_t lbd;
    uint32_t act;
    bool learnt;
    bool removable;
    bool touched;
    Lit data[0];
};

static Clause* clauseNew(const vector<Lit>& ps, bool learnt) {
    Clause* c = (Clause*)malloc(sizeof(Clause) + ps.size() * sizeof(Lit));
    c->size = (uint32_t)ps.size();
    c->learnt = learnt;
    c->act = 0;
    c->lbd = 0;
    c->removable = true;
    c->touched = false;
    for (int i = 0; i < (int)ps.size(); i++) c->data[i] = ps[i];
    return c;
}

struct Watcher {
    Clause* clause;
    Lit blocker;
    Watcher() : clause(nullptr), blocker(lit_Undef) {}
    Watcher(Clause* c, Lit b) : clause(c), blocker(b) {}
};

struct Solver {
    vector<int8_t> assigns;
    vector<Lit> trail;
    vector<int> trail_lim;
    vector<int> level;
    vector<Clause*> reason;
    vector<double> activity;
    vector<int8_t> polarity;
    int qhead;
    int nVars;

    vector<Clause*> clauses;
    vector<Clause*> learnts;
    vector<vector<Watcher>> watches;

    double var_inc, var_decay;
    double cla_inc, cla_decay;

    int64_t nDecisions, nPropagations, nConflicts;

    chrono::time_point<chrono::steady_clock> startTime;
    double timeLimit;
    bool ok;

    vector<int> heap_pos;
    vector<Var> heap;
    int heap_size;

    int max_learnts;
    int64_t next_simplify;
    int64_t next_reduce;
    int reduce_count;

    vector<int> seen;
    int seen_stamp;
    vector<int> ana_seen;
    int ana_stamp;

    int64_t next_timecheck;

    double sumLBD;
    int64_t conflictsSinceLastRestart;
    double lbdQueue[50];
    int lbdQueuePos;
    int lbdQueueSize;

    Solver() : qhead(0), nVars(0),
               var_inc(1.0), var_decay(0.95),
               cla_inc(1.0), cla_decay(0.999),
               nDecisions(0), nPropagations(0), nConflicts(0),
               timeLimit(600.0), ok(true),
               heap_size(0),
               max_learnts(0), next_simplify(2000), next_reduce(1500), reduce_count(0),
               seen_stamp(0), ana_stamp(0), next_timecheck(2000),
               sumLBD(0), conflictsSinceLastRestart(0),
               lbdQueuePos(0), lbdQueueSize(0) {}

    ~Solver() {
        for (auto c : clauses) free(c);
        for (auto c : learnts) free(c);
    }

    void newVar() {
        int v = nVars++;
        assigns.push_back(L_UNDEF);
        level.push_back(-1);
        reason.push_back(nullptr);
        activity.push_back(0.0);
        polarity.push_back(0);
        watches.push_back(vector<Watcher>());
        watches.push_back(vector<Watcher>());
        heap_pos.push_back(-1);
        heap.push_back(v);
        seen.push_back(0);
        ana_seen.push_back(0);
    }

    inline int value(Lit p) const {
        int8_t v = assigns[var(p)];
        if (v == L_UNDEF) return L_UNDEF;
        return sign(p) ? (1 - v) : v;
    }

    inline int decisionLevel() const { return (int)trail_lim.size(); }

    inline void assign(Lit p, Clause* from) {
        assigns[var(p)] = sign(p) ? L_FALSE : L_TRUE;
        level[var(p)] = decisionLevel();
        reason[var(p)] = from;
        trail.push_back(p);
    }

    void attachClause(Clause* cr) {
        watches[neg(cr->data[0])].push_back(Watcher(cr, cr->data[1]));
        watches[neg(cr->data[1])].push_back(Watcher(cr, cr->data[0]));
    }

    void detachClause(Clause* cr) {
        removeW(watches[neg(cr->data[0])], cr);
        removeW(watches[neg(cr->data[1])], cr);
    }

    static void removeW(vector<Watcher>& ws, Clause* cr) {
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

            vector<Watcher>& ws_ref = watches[p];
            if (ws_ref.empty()) continue;

            int ws_sz = (int)ws_ref.size();
            int j = 0;
            for (int i = 0; i < ws_sz; i++) {
                Clause* cr = ws_ref[i].clause;
                Lit blocker = ws_ref[i].blocker;

                if (value(blocker) == L_TRUE) {
                    if (j != i) ws_ref[j] = ws_ref[i];
                    j++;
                    continue;
                }

                Lit first = cr->data[0];
                Lit second = cr->data[1];

                if (first == neg(p)) {
                    cr->data[0] = second;
                    cr->data[1] = first;
                    first = cr->data[0];
                    second = cr->data[1];
                }

                if (second != neg(p)) {
                    if (j != i) ws_ref[j] = ws_ref[i];
                    j++;
                    continue;
                }

                if (value(first) == L_TRUE) {
                    ws_ref[j] = Watcher(cr, first);
                    j++;
                    continue;
                }

                bool found = false;
                for (int k = 2; k < (int)cr->size; k++) {
                    if (value(cr->data[k]) != L_FALSE) {
                        cr->data[1] = cr->data[k];
                        cr->data[k] = neg(p);
                        watches[neg(cr->data[1])].push_back(Watcher(cr, first));
                        found = true;
                        break;
                    }
                }

                if (found) continue;

                ws_ref[j] = ws_ref[i];
                j++;

                if (value(first) == L_UNDEF) {
                    assign(first, cr);
                } else {
                    confl = cr;
                    qhead = (int)trail.size();
                    for (int k = i + 1; k < ws_sz; k++) {
                        if (j != k) ws_ref[j] = ws_ref[k];
                        j++;
                    }
                    break;
                }
            }
            ws_ref.resize(j);
        }
        return confl;
    }

    void analyze(Clause* confl, vector<Lit>& out_learnt, int& out_btlevel, int& out_lbd) {
        seen_stamp++;
        int counter = 0;
        Lit p = lit_Undef;
        int index = (int)trail.size() - 1;
        out_btlevel = 0;
        out_lbd = 0;
        out_learnt.clear();
        out_learnt.push_back(lit_Undef);

        int lbd_set[512];
        int lbd_cnt = 0;

        do {
            for (int i = (p == lit_Undef) ? 0 : 1; i < (int)confl->size; i++) {
                Lit q = confl->data[i];
                Var vq = var(q);
                if (seen[vq] != seen_stamp) {
                    seen[vq] = seen_stamp;
                    if (level[vq] == decisionLevel()) {
                        counter++;
                    } else if (level[vq] > 0) {
                        out_learnt.push_back(q);
                        out_btlevel = max(out_btlevel, level[vq]);
                        if (lbd_cnt < 512) lbd_set[lbd_cnt++] = level[vq];
                    }
                }
            }

            while (index >= 0 && seen[var(trail[index])] != seen_stamp) index--;
            p = trail[index--];
            seen[var(p)] = seen_stamp - 1;
            counter--;
            confl = reason[var(p)];
        } while (counter > 0);

        out_learnt[0] = neg(p);

        if (lbd_cnt < 512) lbd_set[lbd_cnt++] = decisionLevel();
        sort(lbd_set, lbd_set + lbd_cnt);
        out_lbd = (int)(unique(lbd_set, lbd_set + lbd_cnt) - lbd_set);

        if ((int)out_learnt.size() > 1) {
            int max_i = 1;
            for (int i = 2; i < (int)out_learnt.size(); i++) {
                if (level[var(out_learnt[i])] > level[var(out_learnt[max_i])])
                    max_i = i;
            }
            swap(out_learnt[1], out_learnt[max_i]);
        }

        if ((int)out_learnt.size() <= 30) {
            minimizeLearnt(out_learnt);
        }
    }

    void minimizeLearnt(vector<Lit>& learnt) {
        ana_stamp++;
        for (int i = 1; i < (int)learnt.size(); i++) {
            ana_seen[var(learnt[i])] = ana_stamp;
        }

        int j = 1;
        for (int i = 1; i < (int)learnt.size(); i++) {
            if (reason[var(learnt[i])] == nullptr || !minimizeCheck(var(learnt[i]), 0)) {
                learnt[j++] = learnt[i];
            }
        }
        learnt.resize(j);
    }

    bool minimizeCheck(Var v, int depth) {
        if (depth > 30) return false;
        Clause* cr = reason[v];
        if (cr == nullptr) return false;

        for (int i = 0; i < (int)cr->size; i++) {
            Var vq = var(cr->data[i]);
            if (vq == v) continue;
            if (ana_seen[vq] != ana_stamp) {
                if (level[vq] > 0 && reason[vq] != nullptr) {
                    ana_seen[vq] = ana_stamp;
                    if (!minimizeCheck(vq, depth + 1)) {
                        ana_seen[vq] = ana_stamp - 1;
                        return false;
                    }
                    ana_seen[vq] = ana_stamp - 1;
                } else {
                    return false;
                }
            }
        }
        return true;
    }

    void varBumpActivity(Var v) {
        activity[v] += var_inc;
        if (activity[v] > 1e100) {
            for (int i = 0; i < nVars; i++) activity[i] *= 1e-100;
            var_inc *= 1e-100;
        }
        if (heap_pos[v] != -1) heapSiftUp(heap_pos[v]);
    }

    void varDecayActivity() { var_inc /= var_decay; }

    void claBumpActivity(Clause* c) {
        c->act += (uint32_t)cla_inc;
        if (c->act > (1u << 24)) {
            for (auto cl : learnts) cl->act >>= 14;
            cla_inc /= 16384.0;
        }
    }

    void claDecayActivity() { cla_inc /= cla_decay; }

    void addLearnt(vector<Lit>& learnt, int lbd) {
        for (int i = 0; i < (int)learnt.size(); i++)
            varBumpActivity(var(learnt[i]));

        if (learnt.size() == 1) {
            assign(learnt[0], nullptr);
            return;
        }

        Clause* cr = clauseNew(learnt, true);
        cr->lbd = lbd;
        cr->act = (uint32_t)(cla_inc * lbd);
        if (lbd <= 2) cr->removable = false;
        learnts.push_back(cr);
        attachClause(cr);
        assign(learnt[0], cr);
    }

    void heapSiftUp(int i) {
        while (i > 0) {
            int parent = (i - 1) / 2;
            if (activity[heap[parent]] >= activity[heap[i]]) break;
            heap_pos[heap[i]] = parent;
            heap_pos[heap[parent]] = i;
            swap(heap[i], heap[parent]);
            i = parent;
        }
    }

    void heapSiftDown(int i) {
        while (true) {
            int l = 2 * i + 1, r = 2 * i + 2, largest = i;
            if (l < heap_size && activity[heap[l]] > activity[heap[largest]]) largest = l;
            if (r < heap_size && activity[heap[r]] > activity[heap[largest]]) largest = r;
            if (largest == i) break;
            heap_pos[heap[i]] = largest;
            heap_pos[heap[largest]] = i;
            swap(heap[i], heap[largest]);
            i = largest;
        }
    }

    void heapInsert(Var v) {
        if (heap_pos[v] != -1) return;
        heap_pos[v] = heap_size;
        if (heap_size >= (int)heap.size()) heap.push_back(v);
        else heap[heap_size] = v;
        heap_size++;
        heapSiftUp(heap_size - 1);
    }

    void heapUpdate(Var v) {
        if (heap_pos[v] == -1) heapInsert(v);
        else { heapSiftUp(heap_pos[v]); heapSiftDown(heap_pos[v]); }
    }

    Var heapPop() {
        if (heap_size == 0) return var_Undef;
        Var v = heap[0];
        heap_pos[v] = -1;
        heap_size--;
        if (heap_size > 0) {
            heap[0] = heap[heap_size];
            heap_pos[heap[0]] = 0;
            heapSiftDown(0);
        }
        return v;
    }

    void heapBuild() {
        heap_size = 0;
        for (Var v = 0; v < nVars; v++) {
            if (assigns[v] == L_UNDEF) {
                if (heap_size < (int)heap.size()) heap[heap_size] = v;
                else heap.push_back(v);
                heap_pos[v] = heap_size;
                heap_size++;
            }
        }
        for (int i = heap_size / 2 - 1; i >= 0; i--) heapSiftDown(i);
    }

    Lit pickBranchLit() {
        while (heap_size > 0) {
            Var v = heap[0];
            if (assigns[v] == L_UNDEF) return mkLit(v, polarity[v]);
            heapPop();
        }
        return lit_Undef;
    }

    void backtrack(int lvl) {
        while ((int)trail.size() > trail_lim[lvl]) {
            Lit p = trail.back();
            trail.pop_back();
            Var x = var(p);
            assigns[x] = L_UNDEF;
            polarity[x] = sign(p);
            heapUpdate(x);
        }
        qhead = (int)trail.size();
        trail_lim.resize(lvl);
    }

    bool isLocked(Clause* c) const {
        return reason[var(c->data[0])] == c && value(c->data[0]) == L_TRUE;
    }

    void reduceDB() {
        int n = (int)learnts.size();
        sort(learnts.begin(), learnts.end(), [](Clause* a, Clause* b) {
            if (a->removable != b->removable) return a->removable < b->removable;
            if (a->lbd != b->lbd) return a->lbd < b->lbd;
            return a->act < b->act;
        });

        int removed = 0;
        int target = n / 2;
        for (int i = 0; i < n && removed < target; i++) {
            Clause* c = learnts[i];
            if (c->removable && c->size > 2 && !isLocked(c)) {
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
        reduce_count++;
    }

    bool simplify() {
        if (!ok) return false;
        if (decisionLevel() > 0) backtrack(0);
        Clause* confl = propagate();
        if (confl) { ok = false; return false; }

        int j = 0;
        for (int i = 0; i < (int)clauses.size(); i++) {
            Clause* c = clauses[i];
            bool sat = false;
            for (int k = 0; k < (int)c->size; k++) {
                if (value(c->data[k]) == L_TRUE) { sat = true; break; }
            }
            if (sat && !isLocked(c)) {
                detachClause(c);
                free(c);
            } else {
                clauses[j++] = c;
            }
        }
        clauses.resize(j);

        j = 0;
        for (int i = 0; i < (int)learnts.size(); i++) {
            Clause* c = learnts[i];
            bool sat = false;
            for (int k = 0; k < (int)c->size; k++) {
                if (value(c->data[k]) == L_TRUE) { sat = true; break; }
            }
            if (sat && !isLocked(c)) {
                detachClause(c);
                free(c);
            } else {
                if (c->lbd > 2) {
                    seen_stamp++;
                    int new_lbd = 0;
                    for (int k = 0; k < (int)c->size; k++) {
                        int lv = level[var(c->data[k])];
                        if (seen[lv] != seen_stamp) {
                            seen[lv] = seen_stamp;
                            new_lbd++;
                        }
                    }
                    if (new_lbd < (int)c->lbd) c->lbd = new_lbd;
                    if (c->lbd <= 2) c->removable = false;
                }
                learnts[j++] = c;
            }
        }
        learnts.resize(j);
        return true;
    }

    void pureLiteralElim() {
        vector<char> pos_seen(nVars, 0), neg_seen(nVars, 0);
        for (auto c : clauses) {
            bool sat = false;
            for (int k = 0; k < (int)c->size; k++) {
                if (value(c->data[k]) == L_TRUE) { sat = true; break; }
            }
            if (sat) continue;
            for (int k = 0; k < (int)c->size; k++) {
                if (value(c->data[k]) == L_UNDEF) {
                    if (sign(c->data[k])) neg_seen[var(c->data[k])] = 1;
                    else pos_seen[var(c->data[k])] = 1;
                }
            }
        }
        for (Var v = 0; v < nVars; v++) {
            if (assigns[v] != L_UNDEF) continue;
            if (pos_seen[v] && !neg_seen[v]) assign(mkLit(v, 0), nullptr);
            else if (!pos_seen[v] && neg_seen[v]) assign(mkLit(v, 1), nullptr);
        }
    }

    bool varElim(Var v) {
        vector<Clause*> pos_cl, neg_cl;
        for (auto c : clauses) {
            bool has_pos = false, has_neg = false;
            for (int k = 0; k < (int)c->size; k++) {
                if (c->data[k] == mkLit(v, 0)) has_pos = true;
                if (c->data[k] == mkLit(v, 1)) has_neg = true;
            }
            if (has_pos) pos_cl.push_back(c);
            if (has_neg) neg_cl.push_back(c);
        }

        int resolvent_est = (int)(pos_cl.size() * neg_cl.size());
        int occ = (int)(pos_cl.size() + neg_cl.size());
        if (resolvent_est > occ + 20) return false;

        vector<vector<Lit>> new_clauses;
        for (auto pc : pos_cl) {
            for (auto nc : neg_cl) {
                vector<Lit> res;
                bool taut = false;
                for (int i = 0; i < (int)pc->size && !taut; i++) {
                    if (var(pc->data[i]) == v) continue;
                    res.push_back(pc->data[i]);
                }
                for (int i = 0; i < (int)nc->size && !taut; i++) {
                    if (var(nc->data[i]) == v) continue;
                    Lit l = nc->data[i];
                    for (int j2 = 0; j2 < (int)res.size(); j2++) {
                        if (res[j2] == neg(l)) { taut = true; break; }
                    }
                    if (!taut) {
                        bool dup = false;
                        for (int j2 = 0; j2 < (int)res.size(); j2++) {
                            if (res[j2] == l) { dup = true; break; }
                        }
                        if (!dup) res.push_back(l);
                    }
                }
                if (taut) continue;
                if (res.empty()) { ok = false; return false; }
                if (res.size() == 1) {
                    if (value(res[0]) == L_FALSE) { ok = false; return false; }
                    if (value(res[0]) == L_UNDEF) assign(res[0], nullptr);
                } else {
                    new_clauses.push_back(res);
                }
            }
        }

        for (auto c : pos_cl) { detachClause(c); free(c); }
        for (auto c : neg_cl) { detachClause(c); free(c); }

        int j = 0;
        for (int i = 0; i < (int)clauses.size(); i++) {
            bool found = false;
            for (auto c : pos_cl) { if (clauses[i] == c) { found = true; break; } }
            if (!found) for (auto c : neg_cl) { if (clauses[i] == c) { found = true; break; } }
            if (!found) clauses[j++] = clauses[i];
        }
        clauses.resize(j);

        for (auto& cl : new_clauses) {
            Clause* c = clauseNew(cl, false);
            clauses.push_back(c);
            attachClause(c);
        }

        assigns[v] = L_TRUE;
        level[v] = 0;
        return true;
    }

    void preprocess() {
        if (!ok) return;
        pureLiteralElim();
        Clause* confl = propagate();
        if (confl) { ok = false; return; }
    }

    bool glucoseShouldRestart() {
        if (lbdQueueSize < 50) return false;
        double avgRecent = 0;
        for (int i = 0; i < lbdQueueSize; i++) avgRecent += lbdQueue[i];
        avgRecent /= lbdQueueSize;
        double avgGlobal = sumLBD / (double)nConflicts;
        return (avgRecent * 0.8 > avgGlobal && conflictsSinceLastRestart > 100);
    }

    void pushLBD(int lbd) {
        sumLBD += lbd;
        conflictsSinceLastRestart++;
        lbdQueue[lbdQueuePos] = lbd;
        lbdQueuePos = (lbdQueuePos + 1) % 50;
        if (lbdQueueSize < 50) lbdQueueSize++;
    }

    void resetLBDQueue() {
        lbdQueuePos = 0;
        lbdQueueSize = 0;
        conflictsSinceLastRestart = 0;
    }

    bool solve() {
        startTime = chrono::steady_clock::now();
        if (!ok) return false;

        for (auto c : clauses) {
            if (c->size == 0) { ok = false; return false; }
            if (c->size == 1) {
                if (value(c->data[0]) == L_FALSE) { ok = false; return false; }
                if (value(c->data[0]) == L_UNDEF) assign(c->data[0], nullptr);
            }
        }

        Clause* confl = propagate();
        if (confl) { ok = false; return false; }

        preprocess();
        if (!ok) return false;

        simplify();

        for (auto c : clauses) {
            for (int k = 0; k < (int)c->size; k++) {
                activity[var(c->data[k])] += 1.0;
            }
        }

        max_learnts = (int)clauses.size() / 2;
        heapBuild();

        int64_t conflicts_until_restart = 100;
        int restart_count = 0;

        double learntsize_adjust_confl = 100.0;
        int learntsize_adjust_cnt = 0;

        int64_t last_progress_conf = 0;
        bool use_glucose_restart = true;

        while (true) {
            confl = propagate();
            if (confl) {
                nConflicts++;
                if (decisionLevel() == 0) { ok = false; return false; }

                vector<Lit> learnt;
                int btlevel, lbd;
                analyze(confl, learnt, btlevel, lbd);
                backtrack(btlevel);

                if (confl->learnt) claBumpActivity(confl);

                addLearnt(learnt, lbd);
                pushLBD(lbd);

                varDecayActivity();
                claDecayActivity();

                if (lbd <= 3) last_progress_conf = nConflicts;

                bool do_restart = false;
                if (use_glucose_restart && glucoseShouldRestart()) {
                    do_restart = true;
                } else if (nConflicts >= conflicts_until_restart) {
                    restart_count++;
                    int64_t base = 100;
                    int sz = 1, seq = 0;
                    int x = restart_count;
                    while (sz < x + 1) { seq++; sz = 2 * sz + 1; }
                    while (sz - 1 != x) { sz = (sz - 1) >> 1; seq--; x = x % sz; }
                    conflicts_until_restart = nConflicts + base * (int64_t)pow(2.0, seq);
                    do_restart = true;
                } else if (nConflicts - last_progress_conf > 3000 && decisionLevel() > 2) {
                    do_restart = true;
                    last_progress_conf = nConflicts;
                    conflicts_until_restart = nConflicts + 100;
                    restart_count++;
                }

                if (do_restart) {
                    backtrack(0);
                    resetLBDQueue();
                }

                learntsize_adjust_cnt++;
                if (learntsize_adjust_cnt >= (int)learntsize_adjust_confl) {
                    learntsize_adjust_confl *= 1.5;
                    learntsize_adjust_cnt = 0;
                    max_learnts += max_learnts / 8;
                }

                if (nConflicts >= next_reduce) {
                    next_reduce = nConflicts + 15000 + 500 * reduce_count;
                    reduceDB();
                }

                if (nConflicts >= next_simplify) {
                    next_simplify = nConflicts + max(1000, (int)(nConflicts / 2.0));
                    simplify();
                    if (!ok) return false;
                }

                if (nConflicts >= next_timecheck) {
                    next_timecheck = nConflicts + 5000;
                    auto now = chrono::steady_clock::now();
                    double elapsed = chrono::duration<double>(now - startTime).count();
                    if (elapsed > timeLimit) return false;
                }
            } else {
                if ((int)trail.size() == nVars) return true;

                if (use_glucose_restart && glucoseShouldRestart()) {
                    backtrack(0);
                    resetLBDQueue();
                    continue;
                }

                if (nConflicts >= conflicts_until_restart) {
                    restart_count++;
                    int64_t base = 100;
                    int sz = 1, seq = 0;
                    int x = restart_count;
                    while (sz < x + 1) { seq++; sz = 2 * sz + 1; }
                    while (sz - 1 != x) { sz = (sz - 1) >> 1; seq--; x = x % sz; }
                    conflicts_until_restart = nConflicts + base * (int64_t)pow(2.0, seq);
                    backtrack(0);
                    continue;
                }

                Lit next = pickBranchLit();
                if (next == lit_Undef) return true;

                nDecisions++;
                trail_lim.push_back((int)trail.size());
                assign(next, nullptr);
            }
        }
    }

    bool verifyModel() {
        for (auto c : clauses) {
            bool sat = false;
            for (int i = 0; i < (int)c->size; i++) {
                if (value(c->data[i]) == L_TRUE) { sat = true; break; }
            }
            if (!sat) return false;
        }
        for (auto c : learnts) {
            bool sat = false;
            for (int i = 0; i < (int)c->size; i++) {
                if (value(c->data[i]) == L_TRUE) { sat = true; break; }
            }
            if (!sat) return false;
        }
        return true;
    }

    void printModel() {
        for (Var v = 0; v < nVars; v++) {
            if (assigns[v] == L_TRUE) printf("%d ", v + 1);
            else if (assigns[v] == L_FALSE) printf("%d ", -(v + 1));
            else printf("%d ", v + 1);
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
            clause.push_back(mkLit(v, lit < 0 ? 1 : 0));
        }
        if (!clause.empty()) tmpClauses.push_back(clause);
    }

    for (auto& cl : tmpClauses) {
        sort(cl.begin(), cl.end());
        cl.erase(unique(cl.begin(), cl.end()), cl.end());

        bool taut = false;
        for (int i = 1; i < (int)cl.size(); i++) {
            if (cl[i] == neg(cl[i-1])) { taut = true; break; }
        }
        if (taut) continue;

        bool sat = false;
        for (Lit l : cl) {
            if (s->value(l) == L_TRUE) { sat = true; break; }
        }
        if (sat) continue;

        vector<Lit> simplified;
        for (Lit l : cl) {
            if (s->value(l) != L_FALSE) simplified.push_back(l);
        }

        if (simplified.empty()) { s->ok = false; }
        else if (simplified.size() == 1) {
            if (s->value(simplified[0]) == L_FALSE) s->ok = false;
            else s->assign(simplified[0], nullptr);
        } else {
            Clause* c = clauseNew(simplified, false);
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
        fprintf(stderr, "c CPU time              : %.3f s\n", elapsed);
        fprintf(stderr, "c decisions             : %lld\n", (long long)solver->nDecisions);
        fprintf(stderr, "c propagations          : %lld\n", (long long)solver->nPropagations);
        fprintf(stderr, "c conflicts             : %lld\n", (long long)solver->nConflicts);
        delete solver;
        return 20;
    } else if (result) {
        if (solver->verifyModel()) {
            printf("s SATISFIABLE\n");
            printf("v ");
            solver->printModel();
            fprintf(stderr, "c CPU time              : %.3f s\n", elapsed);
            fprintf(stderr, "c decisions             : %lld\n", (long long)solver->nDecisions);
            fprintf(stderr, "c propagations          : %lld\n", (long long)solver->nPropagations);
            fprintf(stderr, "c conflicts             : %lld\n", (long long)solver->nConflicts);
            delete solver;
            return 10;
        } else {
            printf("s UNKNOWN\n");
            fprintf(stderr, "c Model verification failed!\n");
            delete solver;
            return 0;
        }
    } else {
        printf("s UNKNOWN\n");
        fprintf(stderr, "c CPU time              : %.3f s\n", elapsed);
        fprintf(stderr, "c decisions             : %lld\n", (long long)solver->nDecisions);
        fprintf(stderr, "c propagations          : %lld\n", (long long)solver->nPropagations);
        fprintf(stderr, "c conflicts             : %lld\n", (long long)solver->nConflicts);
        delete solver;
        return 0;
    }
}
