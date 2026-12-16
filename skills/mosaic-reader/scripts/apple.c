// Rasterize the system Chinese UI font at a physical pixel size, Retina 2x.
#include <CoreGraphics/CoreGraphics.h>
#include <CoreText/CoreText.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
int main(int argc, char **argv) {
    if (argc != 4) return 2;
    int size = atoi(argv[1]), w = atoi(argv[2]), smooth = atoi(argv[3]);
    if (size < 6 || size > 128 || w < 4 || w > 160) return 2;
    CTFontRef sys = CTFontCreateUIFontForLanguage(kCTFontUIFontSystem, size / 2., NULL);
    CTFontRef font = CTFontCreateForString(sys, CFSTR("字"), CFRangeMake(0, 1));
    CGColorSpaceRef rgb = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    unsigned char *buf = calloc(w * size, 4);
    CGContextRef c = CGBitmapContextCreate(buf,w,size,8,4*w,rgb,kCGImageAlphaPremultipliedLast);
    if (!c || !font) return 3;
    CGContextScaleCTM(c,2,2);
    CGContextSetShouldSmoothFonts(c,smooth);
    CGContextSetAllowsFontSubpixelQuantization(c,false);
    CGContextSetShouldSubpixelQuantizeFonts(c,false);
    CGContextSetShouldSubpixelPositionFonts(c,true);
    int cp;
    while (scanf("%d", &cp) == 1) {
        UniChar ch = cp;
        CGGlyph glyph;
        int ok = cp <= 65535 && CTFontGetGlyphsForCharacters(font,&ch,&glyph,1);
        CGContextSetRGBFillColor(c,1,1,1,1);
        CGContextFillRect(c,CGRectMake(0,0,w,size));
        if (ok) {
            CGSize adv;
            CTFontGetAdvancesForGlyphs(font,kCTFontOrientationHorizontal,&glyph,&adv,1);
            CGPoint pt = {(w-2*adv.width)/4., size/2.-round(size*.87)/2.};
            CGContextSetRGBFillColor(c,0,0,0,1);
            CTFontDrawGlyphs(font,&glyph,&pt,1,c);
        }
        for (int i=0; i<w*size; ++i) putchar(255-buf[4*i]);
    }
    CGContextRelease(c); CGColorSpaceRelease(rgb);
    CFRelease(font); CFRelease(sys); free(buf);
    return ferror(stdout) ? 1 : 0;
}
