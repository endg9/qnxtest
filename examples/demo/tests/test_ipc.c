/* test_ipc.c — QNX native message-passing tests.
 *
 * On a real QNX 8.0 target (__QNX__ defined, built with qcc) this
 * exercises the real kernel IPC: ChannelCreate / MsgSend / MsgReceive
 * / MsgReply / ChannelDestroy. On the host (sim backend, built with
 * gcc) the QNX-only tests are reported as TAP SKIP — clearly labelled,
 * never a fake pass. One pure-logic test (payload round-trip) runs on
 * both, because it does not need the kernel.
 *
 * NOTE: MsgSend() blocks the calling thread until the server replies,
 * so the receive side must run on a second thread — a single thread
 * that MsgSends to its own channel and then MsgReceives would
 * deadlock (nobody is left to receive). The server thread below does
 * MsgReceive/MsgReply while the main thread is blocked in MsgSend.
 * (pthread lives in QNX libc: no extra -l flag is needed with qcc.)
 */
#include <stdio.h>
#include <string.h>
#include "qnx_tap.h"

#ifdef __QNX__
#include <pthread.h>
#include <sys/neutrino.h>
#include <sys/netmgr.h>
#include <errno.h>
#endif

/* Payload shared with the server thread: a tiny request. */
struct ipc_msg {
    int id;
    char text[32];
};

/* Pure logic: encode a payload and decode it back. Runs everywhere. */
static int payload_roundtrip(void)
{
    struct ipc_msg out, in;
    memset(&out, 0, sizeof(out));
    out.id = 42;
    strcpy(out.text, "qnxtest");
    /* Simulate the wire: byte copy, as a channel would deliver. */
    memcpy(&in, &out, sizeof(in));
    return in.id == 42 && strcmp(in.text, "qnxtest") == 0;
}

#ifdef __QNX__
/* Server thread: receive one message on the channel, check it, and
 * reply with the same payload (echo). Runs while the main thread is
 * blocked in MsgSend. */
static int _server_chid;
static int _server_ok;

static void *ipc_server(void *arg)
{
    struct ipc_msg msg;
    int rcvid;
    (void)arg;
    rcvid = MsgReceive(_server_chid, &msg, sizeof(msg), NULL);
    if (rcvid == -1)
        return NULL;
    _server_ok = (msg.id == 7 && strcmp(msg.text, "ping") == 0);
    /* Reply even if the payload check failed: the client must not
     * stay blocked in MsgSend. */
    MsgReply(rcvid, EOK, &msg, sizeof(msg));
    return NULL;
}

/* Real QNX message passing: create a channel, send a message to our
 * own connection from the main thread, receive + reply it on the
 * server thread, and destroy the channel. Each step is reported
 * honestly — no hardcoded passes. Results are left in the
 * _create_ok / _roundtrip_ok / _destroy_ok flags for main(). */
static int _create_ok;
static int _roundtrip_ok;
static int _destroy_ok;

static void channel_roundtrip(void)
{
    int chid, coid;
    pthread_t server;
    struct ipc_msg msg, reply;

    _create_ok = 0;
    _roundtrip_ok = 0;
    _destroy_ok = 0;

    chid = ChannelCreate(0);
    if (chid == -1)
        return;
    _create_ok = 1;

    coid = ConnectAttach(ND_LOCAL_NODE, 0, chid, _NTO_SIDE_CHANNEL, 0);
    if (coid == -1) {
        ChannelDestroy(chid);
        return;
    }
    _server_chid = chid;
    _server_ok = 0;
    if (pthread_create(&server, NULL, ipc_server, NULL) != 0) {
        ConnectDetach(coid);
        ChannelDestroy(chid);
        return;
    }
    memset(&msg, 0, sizeof(msg));
    msg.id = 7;
    strcpy(msg.text, "ping");
    memset(&reply, 0, sizeof(reply));
    if (MsgSend(coid, &msg, sizeof(msg), &reply, sizeof(reply)) == -1) {
        /* No message was queued, so the server is still blocked in
         * MsgReceive: cancel it (a cancellation point) before
         * joining, instead of hanging here. */
        pthread_cancel(server);
        pthread_join(server, NULL);
        ConnectDetach(coid);
        ChannelDestroy(chid);
        return;
    }
    pthread_join(server, NULL);
    _roundtrip_ok = _server_ok &&
        reply.id == 7 && strcmp(reply.text, "ping") == 0;
    ConnectDetach(coid);
    _destroy_ok = (ChannelDestroy(chid) == 0);
}
#endif /* __QNX__ */

int main(void)
{
    tap_plan(4);
    tap_ok(payload_roundtrip(),
           "ipc payload encode/decode round-trip");
#ifdef __QNX__
    tap_diag("running on QNX: real ChannelCreate/MsgSend path");
    channel_roundtrip();
    tap_ok(_create_ok, "ChannelCreate succeeds");
    tap_ok(_roundtrip_ok,
           "MsgSend/MsgReceive/MsgReply round-trip on own channel");
    tap_ok(_destroy_ok, "ChannelDestroy succeeds");
#else
    tap_diag("host build (sim): QNX kernel IPC not available here");
    tap_skip("ChannelCreate succeeds",
             "requires QNX target (ChannelCreate)");
    tap_skip("MsgSend/MsgReceive/MsgReply round-trip on own channel",
             "requires QNX target (MsgSend/MsgReceive/MsgReply)");
    tap_skip("ChannelDestroy succeeds",
             "requires QNX target (ChannelDestroy)");
#endif
    return tap_finish();
}
