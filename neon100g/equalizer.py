"""Independent causal FIR and fixed-point overlap-save models. I/Q pairs use complex integers."""
import cmath
import math

def floorscale(z, scale):
    return complex(int(z.real) // scale, int(z.imag) // scale)

def clip16(z):
    return complex(max(-32768,min(32767,int(z.real))),max(-32768,min(32767,int(z.imag))))

def direct(block, taps, length):
    """Two polarizations, 32 input half-symbols, discard the first 16 and decimate."""
    out = []
    for p in range(2):
        samples = []
        for t in range(16,32,2):
            acc = sum(taps[2*p+q][i]*block[q][t-i] for q in range(2) for i in range(length))
            samples.append(clip16(floorscale(acc,1024)))
        out.append(samples)
    return out

def spectra(taps):
    # Generate physical frequency coefficients directly from the FIR, independent of the FFT RTL.
    result = []
    for path in taps:
        bins = []
        for k in range(32):
            z = sum(h * cmath.exp(-2j*math.pi*k*j/32) for j,h in enumerate(path))
            bins.append(complex(round(z.real),round(z.imag)))
        if any(not -2048 <= part <= 2047 for z in bins for part in (z.real,z.imag)):
            raise ValueError("Channel exceeds signed Q2.10 coefficient range")
        result.append(bins)
    return result

def fixed_fft(values, inverse=False):
    """Recursive even/odd FFT, with the same per-rotation floor as the FPGA."""
    n = len(values)
    if n == 1:
        return list(values)
    even = fixed_fft(values[::2],inverse)
    odd = fixed_fft(values[1::2],inverse)
    first, second = [], []
    for k,(a,b) in enumerate(zip(even,odd)):
        angle = (1 if inverse else -1) * 2*math.pi*k/n
        w = complex(round(4096*math.cos(angle)),round(4096*math.sin(angle)))
        turn = floorscale(b*w,4096)
        first.append(a+turn)
        second.append(a-turn)
    return first+second

def frequency(block, coefficients):
    inputs = [fixed_fft(pol) for pol in block]
    out = []
    for p in range(2):
        bins = [floorscale(sum(inputs[q][k]*coefficients[2*p+q][k] for q in range(2)),1024)
                for k in range(32)]
        folded = [bins[k]+bins[k+16] for k in range(16)]
        decoded = fixed_fft(folded,inverse=True)[8:]
        out.append([clip16(floorscale(z,32)) for z in decoded])
    return out
