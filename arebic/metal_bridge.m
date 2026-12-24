// Synchronous Metal backend for ctypes. Each Python simulation owns one context.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdint.h>
#include <string.h>

@interface AREBICMetalContext : NSObject {
@public
    id<MTLDevice> device;
    id<MTLCommandQueue> queue;
    id<MTLComputePipelineState> pipeline;
    id<MTLBuffer> inputs, outputs;
}
@end

@implementation AREBICMetalContext
@end

// Keep the C string valid UTF-8 even if a compiler diagnostic exceeds its buffer.
static void writeText(char *dest, NSUInteger capacity, NSString *text) {
    if (!dest) return;
    NSUInteger used = 0;
    [text getBytes:dest maxLength:capacity - 1 usedLength:&used
          encoding:NSUTF8StringEncoding options:0
             range:NSMakeRange(0, text.length) remainingRange:NULL];
    dest[used] = '\0';
}

static int fail(char *error, NSString *message) {
    writeText(error, 4096, message);
    return 1;
}

void *arebic_open(const char *shader_source, char *device_name, char *error) {
    @autoreleasepool {
        if (error) error[0] = '\0';
        if (device_name) device_name[0] = '\0';
        @try {
            AREBICMetalContext *ctx = [AREBICMetalContext new];
            ctx->device = MTLCreateSystemDefaultDevice();
            if (!ctx->device) {
                fail(error, @"No accessible Metal device");
                return NULL;
            }
            ctx->queue = [ctx->device newCommandQueue];
            if (!ctx->queue) {
                fail(error, @"Cannot create Metal command queue");
                return NULL;
            }
            NSString *source = shader_source ? [NSString stringWithUTF8String:shader_source] : nil;
            if (!source.length) {
                fail(error, @"Expected UTF-8 Metal shader source");
                return NULL;
            }
            NSError *issue = nil;
            id<MTLLibrary> library = [ctx->device newLibraryWithSource:source
                                                               options:nil error:&issue];
            if (!library) {
                fail(error, issue.localizedDescription ?: @"Metal shader compilation failed");
                return NULL;
            }
            id<MTLFunction> kernel = [library newFunctionWithName:@"reserve"];
            if (!kernel) {
                fail(error, @"Metal shader is missing the reserve kernel");
                return NULL;
            }
            ctx->pipeline = [ctx->device newComputePipelineStateWithFunction:kernel error:&issue];
            if (!ctx->pipeline) {
                fail(error, issue.localizedDescription ?: @"Cannot build Metal compute pipeline");
                return NULL;
            }
            if (ctx->pipeline.threadExecutionWidth != 32 ||
                ctx->pipeline.maxTotalThreadsPerThreadgroup < 32) {
                fail(error, @"The reserve kernel requires a 32-thread Metal SIMD group");
                return NULL;
            }
            writeText(device_name, 256, ctx->device.name);
            return (__bridge_retained void *)ctx;
        } @catch (NSException *exception) {
            fail(error, exception.reason ?: @"Metal initialization exception");
            return NULL;
        }
    }
}

int arebic_run(void *context, const void *input, size_t input_bytes,
               void *output, size_t output_bytes, uint32_t count, char *error) {
    @autoreleasepool {
        if (error) error[0] = '\0';
        if (!context || !input || !output || !input_bytes || !output_bytes || !count)
            return fail(error, @"Expected a Metal context and nonempty reservation buffers");
        AREBICMetalContext *ctx = (__bridge AREBICMetalContext *)context;
        @try {
            @synchronized (ctx) {
                if (ctx->inputs.length < input_bytes)
                    ctx->inputs = [ctx->device newBufferWithLength:input_bytes
                                                           options:MTLResourceStorageModeShared];
                if (ctx->outputs.length < output_bytes)
                    ctx->outputs = [ctx->device newBufferWithLength:output_bytes
                                                            options:MTLResourceStorageModeShared];
                if (!ctx->inputs || !ctx->outputs)
                    return fail(error, @"Cannot allocate shared Metal buffers");
                memcpy(ctx->inputs.contents, input, input_bytes);
                id<MTLCommandBuffer> command = [ctx->queue commandBuffer];
                id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
                if (!encoder) return fail(error, @"Cannot create Metal compute encoder");
                [encoder setComputePipelineState:ctx->pipeline];
                [encoder setBuffer:ctx->inputs offset:0 atIndex:0];
                [encoder setBuffer:ctx->outputs offset:0 atIndex:1];
                [encoder setBytes:&count length:sizeof(count) atIndex:2];
                [encoder dispatchThreadgroups:MTLSizeMake(1, 1, 1)
                       threadsPerThreadgroup:MTLSizeMake(32, 1, 1)];
                [encoder endEncoding];
                [command commit];
                [command waitUntilCompleted];
                if (command.status != MTLCommandBufferStatusCompleted)
                    return fail(error, command.error.localizedDescription ?: @"Metal dispatch failed");
                memcpy(output, ctx->outputs.contents, output_bytes);
                return 0;
            }
        } @catch (NSException *exception) {
            return fail(error, exception.reason ?: @"Metal dispatch exception");
        }
    }
}

void arebic_close(void *context) {
    @autoreleasepool {
        (void)(__bridge_transfer AREBICMetalContext *)context;
    }
}
