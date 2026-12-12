#include <stdio.h>

#define N 9

const int puzzle[N][N] = {
    {5, 3, 0, 0, 7, 0, 0, 0, 0},
    {6, 0, 0, 1, 9, 5, 0, 0, 0},
    {0, 9, 8, 0, 0, 0, 0, 6, 0},
    {8, 0, 0, 0, 6, 0, 0, 0, 3},
    {4, 0, 0, 8, 0, 3, 0, 0, 1},
    {7, 0, 0, 0, 2, 0, 0, 0, 6},
    {0, 6, 0, 0, 0, 0, 2, 8, 0},
    {0, 0, 0, 4, 1, 9, 0, 0, 5},
    {0, 0, 0, 0, 8, 0, 0, 7, 9}
};
int board[N][N];
unsigned int row_used[N];
unsigned int col_used[N];
unsigned int box_used[N];
int calls = 0;
int backtracks = 0;

static int initialize(void)
{
    for (int row = 0; row < N; ++row) {
        for (int col = 0; col < N; ++col) {
            int value = puzzle[row][col];
            board[row][col] = value;
            if (value == 0) {
                continue;
            }
            if (value < 1 || value > 9) {
                return 0;
            }
            int box = (row / 3) * 3 + col / 3;
            unsigned int bit = 1u << value;
            if ((row_used[row] | col_used[col] | box_used[box]) & bit) {
                return 0;
            }
            row_used[row] |= bit;
            col_used[col] |= bit;
            box_used[box] |= bit;
        }
    }
    return 1;
}

static int solve(int cell)
{
    ++calls;
    while (cell < N * N && board[cell / N][cell % N] != 0) {
        ++cell;
    }
    if (cell == N * N) {
        return 1;
    }
    int row = cell / N;
    int col = cell % N;
    int box = (row / 3) * 3 + col / 3;
    unsigned int used = row_used[row] | col_used[col] | box_used[box];
    for (int value = 1; value <= N; ++value) {
        unsigned int bit = 1u << value;
        if (used & bit) {
            continue;
        }
        board[row][col] = value;
        row_used[row] |= bit;
        col_used[col] |= bit;
        box_used[box] |= bit;
        if (solve(cell + 1)) {
            return 1;
        }
        board[row][col] = 0;
        row_used[row] &= ~bit;
        col_used[col] &= ~bit;
        box_used[box] &= ~bit;
        ++backtracks;
    }
    return 0;
}

static int valid_solution(void)
{
    for (int row = 0; row < N; ++row) {
        unsigned int row_mask = 0;
        unsigned int col_mask = 0;
        unsigned int box_mask = 0;
        for (int col = 0; col < N; ++col) {
            int value = board[row][col];
            if (value < 1 || value > N || (puzzle[row][col] && puzzle[row][col] != value)) {
                return 0;
            }
            row_mask |= 1u << value;
            col_mask |= 1u << board[col][row];
            box_mask |= 1u << board[(row / 3) * 3 + col / 3][(row % 3) * 3 + col % 3];
        }
        if (row_mask != 0x3feu || col_mask != 0x3feu || box_mask != 0x3feu) {
            return 0;
        }
    }
    return 1;
}

int main(int hartid, int num_cores)
{
    (void)hartid;
    (void)num_cores;
    if (!initialize() || !solve(0) || !valid_solution()) {
        printf("Sudoku failed\n");
        return 1;
    }
    printf("Sudoku solved\n");
    for (int row = 0; row < N; ++row) {
        for (int col = 0; col < N; ++col) {
            printf("%s%d", col == 0 ? "" : " ", board[row][col]);
        }
        printf("\n");
    }
    printf("calls=%d backtracks=%d\n", calls, backtracks);
    return backtracks > 0 ? 0 : 1;
}
