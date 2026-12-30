// SPDX-License-Identifier: AGPL-3.0-or-later
#include <onnxruntime_cxx_api.h>
#include <cstdio>
#include <unistd.h>
#include <vector>
#ifndef SIDE
#define SIDE 256
#endif
constexpr int pixels = SIDE * SIDE;
int main(int argc,char** argv) try {
    if(argc!=4) return 2;
    FILE* result=fdopen(dup(1),"wb");
    dup2(2,1);
    Ort::Env env(ORT_LOGGING_LEVEL_WARNING,"modnet");
    Ort::SessionOptions opts;
    opts.SetIntraOpNumThreads(2);
    opts.AddConfigEntry("session.intra_op.allow_spinning","0");
    opts.AppendExecutionProvider_VitisAI({{"config_file",argv[2]}, {"cacheDir",argv[3]}, {"cacheKey","modnet"+std::to_string(SIDE)}});
    Ort::Session session(env,argv[1],opts);
    auto mem=Ort::MemoryInfo::CreateCpu(OrtArenaAllocator,OrtMemTypeDefault);
    std::vector<float> data(3*pixels);
    int64_t shape[]={1,3,SIDE,SIDE};
    auto tensor=Ort::Value::CreateTensor<float>(mem,data.data(),data.size(),shape,4);
    const char* in[]={"input"},*out[]={"output"};
    while(fread(data.data(),sizeof(float),data.size(),stdin)==data.size()){
        auto res=session.Run(Ort::RunOptions{nullptr},in,&tensor,1,out,1);
        if(res[0].GetTensorTypeAndShapeInfo().GetElementCount()!=pixels) return 3;
        if(fwrite(res[0].GetTensorData<float>(),sizeof(float),pixels,result)!=pixels) return 4;
        fflush(result);
    }
    return 0;
} catch(const std::exception& e){fprintf(stderr,"%s\n",e.what());return 1;}
