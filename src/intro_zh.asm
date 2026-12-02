; Captive setup in mode 13h. The option protocol follows the original INTRO
; image offsets 0039h..00d9h, including the byte underflow in the conflict test.
bits 16
cpu 286

section header start=0
    db 'MZ'
    dw (file_end-entry+32) % 512, (file_end-entry+32+511) / 512
    dw 0,2                     ; no relocation, 32-byte header
    dw 32,32                   ; reserve a 512-byte stack
    dw (file_end-entry+15)/16,512 ; SS:SP
    dw 0,0,0,0x1c,0           ; checksum, IP:CS, relocation offset, overlay
    times 32-($-$$) db 0

section .text follows=header vstart=0
entry:
    cld
    mov ah,0x0f
    int 0x10
    xor bx,bx
    mov ds,bx
    mov [0x04f3],al
    mov ax,0x0013
    int 0x10
    push cs
    pop ds
    mov ax,0xa000
    mov es,ax
    mov dx,0x3c8
    xor al,al
    out dx,al
    inc dx
    mov si,palette
    mov cx,palette_end-palette
    rep outsb

    mov si,page0
    mov ch,'2'
    call question
    mov di,0x04f0
    call write_bda
    mov si,page1
    mov ch,'4'
    call question
    mov di,0x04f1
    call write_bda
    mov si,page2
    mov ch,'3'
    call question
    mov di,0x04f2
    call write_bda
    mov dl,al
    mov di,0x04f4
    mov al,3
    call write_bda
    push ds
    mov ds,bx                   ; write_bda leaves BX zero
    mov ah,[0x04f1]
    pop ds
    dec ah
    cmp ah,dl
    jne .done
    mov si,page3
    mov ch,'3'
    call question
    inc al
    cmp al,3
    jne .preference
    mov al,0x80
.preference:
    mov di,0x04f4
    call write_bda
.done:
    mov si,page4
    call panel
    mov ax,0x4c00
    int 0x21

write_bda:
    push ds
    xor bx,bx
    mov ds,bx
    mov [di],al
    pop ds
    ret

question:
    mov [last_key],ch
    call panel
.key:
    xor ax,ax
    int 0x16
    cmp al,'1'
    jb .key
    cmp al,[last_key]
    ja .key
    sub al,'1'
    push ax
    cbw
    mov bx,ax
    shl bx,1
    mov di,[option_positions+bx]
    push si
    mov si,[option_lines+bx]
    ; Scan from the page's prompt to the selected option and recolor it.
    mov bx,[active_page]
.next_line:
    add bx,3
.next_char:
    cmp byte [bx],0
    lea bx,[bx+1]
    jne .next_char
    dec si
    jnz .next_line
    lea si,[bx+3]
    mov [last_option],si
    mov dl,5
    call draw_line
    pop si
    pop ax
    ret

panel:
    mov [active_page],si
    xor di,di
    mov ax,0x0101
    mov cx,32000
    rep stosw
    mov di,24*320+32
    mov bp,152
.fill:
    mov ax,0x0202
    mov cx,128
    rep stosw
    add di,64
    dec bp
    jnz .fill
    mov ax,0x0303
    mov di,24*320+32
    mov cx,128
    rep stosw
    mov di,55*320+50
    mov cx,110
    rep stosw
    mov di,175*320+32
    mov cx,128
    rep stosw
    push si
    mov si,title
    call draw_page
    pop si
    cmp word [last_option],0
    je draw_page
    push si
    mov si,[last_option]
    mov di,158*320+54
    mov dl,5
    call draw_line
    pop si

draw_page:
    lodsw
    test ax,ax
    jz .done
    mov di,ax
    lodsb
    mov dl,al
    call draw_line
    jmp draw_page
.done:
    ret

draw_line:
    lodsb
    test al,al
    jz .end
    cbw
    dec ax
    imul bx,ax,21
    xor ax,ax
    mov al,[glyphs+bx]
    push ax
    push di
    inc bx
    mov bp,10
.row:
    mov ax,[glyphs+bx]
    mov cx,10
.column:
    shl ax,1
    jnc .blank
    mov [es:di],dl
.blank:
    inc di
    loop .column
    add di,310
    add bx,2
    dec bp
    jnz .row
    pop di
    pop ax
    add di,ax
    jmp draw_line
.end:
    ret

last_key db 0
last_option dw 0
active_page dw 0
option_positions dw 95*320+54,112*320+54,129*320+54,146*320+54
option_lines dw 1,2,3,4
palette:
    db 0,0,0, 2,4,9, 5,9,16, 19,48,54, 61,49,24, 27,59,40, 57,59,63
palette_end:
%include "intro_zh_glyphs.inc"
file_end:
