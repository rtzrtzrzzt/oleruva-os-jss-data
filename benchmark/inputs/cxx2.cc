#include "oleruva-native-cxx.h"
#include <cstdio>
#include <unistd.h>
extern "C" int oleruva_cxx_runtime_probe(void);
int main(int argc,char **argv,char **envp) {
    (void)argv;(void)envp;
    int result=oleruva_cxx_runtime_probe();
    if(result)return result;
    unsigned char entropy[32];
    if(getentropy(entropy,sizeof(entropy)))return 50;
    const auto *info=oleruva_cxx_native_info();
    if(std::printf("NATIVE_CXX2_COMPLETE argc=%d pid=%llu runtime=verified entropy_bytes=%zu\n",argc,
        (unsigned long long)info->pid,sizeof(entropy))<0)return 51;
    return 0;
}
