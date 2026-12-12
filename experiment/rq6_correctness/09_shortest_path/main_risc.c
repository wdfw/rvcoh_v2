#include <stdio.h>

#define N 6
#define INF 1000000

int graph[N][N] = {
    {0, 7, 9, 0, 0, 14},
    {7, 0, 10, 15, 0, 0},
    {9, 10, 0, 11, 0, 2},
    {0, 15, 11, 0, 6, 0},
    {0, 0, 0, 6, 0, 9},
    {14, 0, 2, 0, 9, 0}
};
int distance[N];
int visited[N];

static void shortest_paths(int start)
{
    for (int i = 0; i < N; ++i) {
        distance[i] = i == start ? 0 : INF;
        visited[i] = 0;
    }
    for (int step = 0; step < N; ++step) {
        int next = -1;
        for (int i = 0; i < N; ++i) {
            if (!visited[i] && (next < 0 || distance[i] < distance[next])) {
                next = i;
            }
        }
        if (next < 0 || distance[next] == INF) {
            break;
        }
        visited[next] = 1;
        for (int i = 0; i < N; ++i) {
            if (!visited[i] && graph[next][i] > 0) {
                int candidate = distance[next] + graph[next][i];
                if (candidate < distance[i]) {
                    distance[i] = candidate;
                }
            }
        }
    }
}

int main(int hartid, int num_cores)
{
    (void)hartid;
    (void)num_cores;
    int expected[N] = {0, 7, 9, 20, 20, 11};
    shortest_paths(0);
    printf("distance=");
    for (int i = 0; i < N; ++i) {
        printf("%s%d", i == 0 ? "" : " ", distance[i]);
    }
    printf("\n");
    for (int i = 0; i < N; ++i) {
        if (distance[i] != expected[i]) {
            return 1;
        }
    }
    return 0;
}
