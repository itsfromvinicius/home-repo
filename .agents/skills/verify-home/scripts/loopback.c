#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int negar(const char *operacao) {
    int fd = open(getenv("VERIFY_HOME_REDE"), O_WRONLY | O_APPEND | O_CREAT, 0600);
    size_t n = strlen(operacao);
    if (fd < 0 || write(fd, operacao, n) != (ssize_t)n) _exit(125);
    close(fd);
    errno = EACCES;
    return -1;
}

static int externo(const struct sockaddr *destino) {
    if (!destino) return 0;
    if (destino->sa_family == AF_INET) {
        const struct sockaddr_in *v4 = (const void *)destino;
        return ntohl(v4->sin_addr.s_addr) != INADDR_LOOPBACK;
    }
    if (destino->sa_family == AF_INET6) {
        const struct sockaddr_in6 *v6 = (const void *)destino;
        return !IN6_IS_ADDR_LOOPBACK(&v6->sin6_addr);
    }
    return 0;
}

int getaddrinfo(const char *host, const char *service, const struct addrinfo *hints, struct addrinfo **out) {
    typeof(&getaddrinfo) original = dlsym(RTLD_NEXT, "getaddrinfo");
    if (host && !strcmp(host, "localhost")) host = "127.0.0.1";
    if (host && strcmp(host, "127.0.0.1") && strcmp(host, "::1")) {
        negar("getaddrinfo\n");
        return EAI_NONAME;
    }
    return original(host, service, hints, out);
}

int connect(int fd, const struct sockaddr *addr, socklen_t len) {
    if (externo(addr)) return negar("connect\n");
    typeof(&connect) original = dlsym(RTLD_NEXT, "connect");
    return original(fd, addr, len);
}

ssize_t sendto(int fd, const void *buf, size_t size, int flags, const struct sockaddr *addr, socklen_t len) {
    if (externo(addr)) return negar("sendto\n");
    typeof(&sendto) original = dlsym(RTLD_NEXT, "sendto");
    return original(fd, buf, size, flags, addr, len);
}

ssize_t sendmsg(int fd, const struct msghdr *msg, int flags) {
    if (externo(msg->msg_name)) return negar("sendmsg\n");
    typeof(&sendmsg) original = dlsym(RTLD_NEXT, "sendmsg");
    return original(fd, msg, flags);
}

int sendmmsg(int fd, struct mmsghdr *msgs, unsigned int count, int flags) {
    for (unsigned int i = 0; i < count; ++i) {
        if (externo(msgs[i].msg_hdr.msg_name)) return negar("sendmmsg\n");
    }
    typeof(&sendmmsg) original = dlsym(RTLD_NEXT, "sendmmsg");
    return original(fd, msgs, count, flags);
}
