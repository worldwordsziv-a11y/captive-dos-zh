bits 16
cpu 386
org 0

; The build reads this directory to install relocated far calls.
dw startup, render, mission, copyright, system_title, shop_gate, shop_home
dw list_row, material_row, grade_row, skills_row, disk_click
dw skip_row, skill_confirm, disk_format, numeric_gate+2, disk_gui_gate+2, code_end
%ifdef TRAINER
dw trainer_irq, trainer_tick, trainer_hp, trainer_condition, trainer_ammo
dw trainer_present, trainer_password, trainer_transition
%endif

%define COLOR       0xae60
%define LINE        0xae62
%define START_X     0xae64
%define BOLD        0xae5c
%define SELECTORS   0xbfd0
%define RESOURCE_HEADER 14

game_base dw 0
zhres_seg dw 0
handle dw 0
stride dw 160
clip_width dw 144
clip_height dw 115
depth db 0
line_cjk db 0
compact_cjk db 0
vector_mode db 0
shadow db 0
disk_page dw 0
format_drive db 0
resource_name db 'ZHRES.DAT',0
resource_error db 'CAPPO: ZHRES.DAT missing or invalid.',13,10,'$'

startup:
    push bp
    mov bp,sp
    pushf
    pusha
    push ds
    push es
    mov ax,[bp+4]                 ; caller's original CS
    mov [cs:game_base],ax
    mov es,ax
    cmp byte [es:0x13],0
    jne .video_error
    cmp word [cs:zhres_seg],0
    jne .ready
    push cs
    pop ds
    mov dx,resource_name
    mov ax,0x3d00
    int 0x21
    jc .error
    mov [handle],ax
    mov bx,(RESOURCE_SIZE+16)/16   ; space for EOF probe
    mov ah,0x48
    int 0x21
    jc .close_error
    mov ds,ax
    mov bx,[cs:handle]
    xor dx,dx
    mov cx,RESOURCE_SIZE+1
    mov ah,0x3f
    int 0x21
    jc .free_error
    cmp ax,RESOURCE_SIZE
    jne .free_error
    cmp dword [0],0x345a5043      ; CPZ4
    jne .free_error
    cmp dword [4],(RESOURCE_STRINGS << 16) | 1
    jne .free_error
    cmp dword [8],(RESOURCE_HEADER << 16) | RESOURCE_GLYPHS
    jne .free_error
    cmp word [12],RESOURCE_GLYPHS_OFFSET
    jne .free_error
    mov bx,[cs:handle]
    mov ah,0x3e
    int 0x21
    mov [cs:zhres_seg],ds
.ready:
    pop es
    pop ds
    popa
    popf
    pop bp
    mov es,[cs:game_base]
    mov di,0x42ac
    retf
.free_error:
    push ds
    pop es
    mov ah,0x49
    int 0x21
.close_error:
    mov bx,[cs:handle]
    mov ah,0x3e
    int 0x21
.error:
    push cs
    pop ds
    mov dx,resource_error
    jmp short .quit
.video_error:
    push cs
    pop ds
    mov dx,video_error
.quit:
    push dx
    mov ax,3
    int 0x10
    pop dx
    mov ah,9
    int 0x21
    ; The game already installed its timer and keyboard handlers.
    ; Use its failure exit so DOS regains the original vectors.
    pop es
    pop ds
    popa
    popf
    pop bp
    add sp,4
    push word [cs:game_base]
    push word 0x01aa
    retf
video_error db 'CAPPO: Chinese edition requires VGA mode.',13,10,'$'

; A7BF enters with the original renderer's cursor and DS. Keep DS intact
; so original game variables and the numeric expansion routine remain live.
render:
    push fs
    push gs
    push bp
    push ds
    pop fs
    cmp byte [cs:depth],0
    jne .nested
    call surface
    call remember_disk_page
    call panel_rules
    mov byte [cs:line_cjk],0
    mov byte [cs:compact_cjk],0
    cmp si,0xa74d                ; item-inspect armor and agility
    je .compact
    cmp si,0xa762                ; item-inspect energy and condition
    je .compact
    cmp si,0xa774                ; item-inspect ammunition
    je .compact
    cmp si,0xa793                ; item-inspect jam notice
    je .compact
    cmp si,0xa7b7                ; item-inspect power drain
    je .compact
    cmp word [cs:stride],160
    jne .nested
    cmp word [0x8d03],0          ; active shop
    je .nested
    cmp si,0xabf4                ; shop headers and option text
    jb .nested
    cmp si,0xad7e
    jbe .compact
    cmp si,0xb8b0                ; shop draws names from the original item tables
    jb .nested
    cmp si,0xbca5
    jae .nested
.compact:
    mov byte [cs:compact_cjk],1
.nested:
    cmp byte [cs:depth],8
    jae .exit
    mov gs,[cs:zhres_seg]
    inc byte [cs:depth]
    call stream
    dec byte [cs:depth]
.exit:
    pop bp
    pop gs
    pop fs
    retf

surface:
    mov byte [cs:shadow],0xff
    cmp byte [0x934a],0
    jne .no_shadow
    mov byte [cs:shadow],0
.no_shadow:
    mov word [cs:stride],160
    mov word [cs:clip_width],144
    mov word [cs:clip_height],115
    mov ax,es
    sub ax,[cs:game_base]
    cmp ax,0x1bba
    je .done
    mov word [cs:stride],320
    mov word [cs:clip_width],320
    mov word [cs:clip_height],200
.done:
    ret

stream:
.next:
    fs lodsb
    test al,al
    jz .end
.dispatch:
    cmp al,0x80
    jae .color
    cmp al,0x20
    jae .ascii
    cmp al,0x10
    jae .cjk
    cmp al,0x0f
    je .redirect
    cmp al,0x0e
    je .slot_status
    cmp al,0x0a
    je .newline
    cmp al,0x0d
    je .halfline
    cmp al,0x02
    je .set_x
    cmp al,0x03
    je .condition
    cmp al,0x04
    je .variable
    cmp al,0x05
    je .bold_on
    cmp al,0x06
    je .bold_off
    cmp al,0x07
    je .set_y
    cmp al,0x08
    je .skill
    cmp al,0x09
    je .live_digits
    cmp al,0x0b
    je .sfx
    cmp al,0x0c
    je .music
    jmp .next
.end:
    ret
.slot_status:
    cmp word [cs:disk_page],0xa85c
    je .next
    cmp word [cs:disk_page],0xa7fe
    je .next
    ret
.color:
    and ax,0x7f
    mov [COLOR],ax
    jmp .next
.ascii:
    call ascii_glyph
    jmp .next
.cjk:
    call glyph_pointer
    jc .next
    mov byte [cs:line_cjk],1
    mov dx,10
    call bitmap
    add di,10
    jmp .next
.redirect:
    fs lodsb
    mov bl,al
    fs lodsb
    test bl,bl
    jz .next
    sub al,1
    jc .next
    mov ah,255
    mul ah
    xor bh,bh
    dec bx
    add bx,ax
    cmp bx,RESOURCE_STRINGS
    jae .next
    cmp byte [cs:depth],8
    jae .next
    shl bx,1
    pushf
    push fs
    push si
    push gs
    pop fs
    mov si,[fs:bx+RESOURCE_HEADER]
    inc byte [cs:depth]
    call stream
    dec byte [cs:depth]
    pop si
    pop fs
    popf
    jmp .next
.newline:
    mov ax,6
    cmp byte [cs:line_cjk],0
    je .move_y
    mov ax,11
    jmp short .move_y
.halfline:
    mov ax,3
.move_y:
    imul ax,[cs:stride]
    add [LINE],ax
    jmp short .restart_line
.set_y:
    fs lodsb
    movzx ax,al
    imul ax,[cs:stride]
    mov [LINE],ax
.restart_line:
    mov byte [cs:line_cjk],0
    mov di,[LINE]
    add di,[START_X]
    jmp .next
.set_x:
    ; A79B increments the header X. Inline X is already a panel coordinate.
    fs lodsb
    movzx di,al
    add di,[LINE]
    jmp .next
.condition:
    fs lodsb
    cmp al,0xff                  ; the shop's left label shares the amount field
    jne .skill_condition
    cmp word [0x8d0b],0
    je .next
    jmp short .skip
.skill_condition:
    movzx bx,al
    add bx,[0x8dc1]
    cmp byte [bx],8
    ja .next
.skip:
    fs lodsb
    test al,al
    jz .end
    cmp al,0x10
    jb .skip_control
    cmp al,0x20
    jae .skip_color
    inc si                       ; skip a CJK trail, even if it is 9F
    jmp short .skip
.skip_control:
    cmp al,2
    jb .skip
    cmp al,4
    jbe .skip_operand
    cmp al,7
    jne .skip
.skip_operand:
    inc si
    jmp short .skip
.skip_color:
    cmp al,0x9f
    jne .skip
    jmp .color
.live_digits:
    cmp byte [cs:vector_mode],0
    jne .mission_digits
    cmp word [cs:disk_page],0xa8fa
    jne .next
    mov al,[cs:format_drive]
    add al,'0'
    call ascii_glyph
    jmp .next
.mission_digits:
    push si
    mov si,0xc930
    mov cx,4
.digit:
    lodsb
    call ascii_glyph
    loop .digit
    pop si
    jmp .next
.skill:
    mov al,[0xabbd]
    jmp short .expand
.variable:
    fs lodsb
.expand:
    cmp al,0x2c
    ja .next
    cmp byte [cs:depth],8
    jae .next
    pushf
    push si
    push fs
    push ds
    pop fs
    call far [cs:numeric_gate]
    pop fs
    pop si
    popf
    jmp .next
.sfx:
    mov al,[0x5d87]
    jmp short .live_bold
.music:
    mov al,[0x5d92]
.live_bold:
    mov word [COLOR],0x19
    cmp al,5
    jne .bold_off
    mov word [COLOR],0x11
    jmp .bold_on
.bold_off:
    mov word [BOLD],0
    jmp .next
.bold_on:
    mov word [BOLD],-1
    jmp .next

; Input AL is a lead, FS:SI is at the trail. Output BX is an atlas offset.
glyph_pointer:
    sub al,0x10
    mov ah,223
    mul ah
    mov bx,ax
    fs lodsb
    sub al,0x20
    jc .bad
    cmp al,223
    jae .bad
    xor ah,ah
    add bx,ax
    cmp bx,RESOURCE_GLYPHS
    jae .bad
    imul bx,20
    add bx,RESOURCE_GLYPHS_OFFSET
    clc
    ret
.bad:
    stc
    ret

ascii_glyph:
    cmp al,0x20
    jne .draw
    add di,4
    ret
.draw:
    cmp al,0x3f
    jbe .index
    and al,0x3f
.index:
    movzx bx,al
    shl bx,3
    add bx,0xc238
    movzx ax,byte [bx]
    inc bx
    cmp word [BOLD],0
    je .width
    inc ax
.width:
    push ax
    mov dx,5
    call bitmap
    pop ax
    add di,ax
    ret

; BX = bitmap, DX = rows. CJK uses GS, 16 bits/row, 10 pixels.
; The original game font uses DS and five rows of eight bits.
bitmap:
    pusha
    mov bp,sp
    sub sp,10
    ; locals: -2 x, -4 y, -6 row count, -8 pixel count, -10 ink
    mov [bp-6],dx
    mov word [bp-8],10
    mov ax,di
    sub ax,[LINE]
    mov [bp-2],ax
    mov ax,[LINE]
    xor dx,dx
    cmp byte [cs:vector_mode],0
    je .panel_y
    cwd
    idiv word [cs:stride]
    jmp short .ascii_y
.panel_y:
    div word [cs:stride]
    add [bp-2],dx
.ascii_y:
    cmp word [bp-6],5
    jne .got_y
    mov word [bp-8],8
    cmp byte [cs:line_cjk],0
    jne .lower_ascii
    mov dx,fs
    cmp dx,[cs:zhres_seg]
    jne .got_y
.lower_ascii:
    add ax,3
.got_y:
    mov [bp-4],ax
    mov dx,[COLOR]
    and dl,0x1f
    mov [bp-10],dl
.row:
    cmp word [bp-8],10
    jne .ascii_row
    mov dx,[gs:bx]
    add bx,2
    cmp byte [cs:compact_cjk],0
    je .cjk_row_ready
    cmp word [bp-6],5           ; merge the middle two source rows
    jne .cjk_row_ready
    or dx,[gs:bx]
    add bx,2
    dec word [bp-6]
.cjk_row_ready:
    xchg dl,dh
    jmp short .row_y
.ascii_row:
    mov dh,[bx]
    xor dl,dl
    inc bx
    cmp word [BOLD],0
    je .row_y
    mov al,dh
    shr dh,1
    or dh,al
.row_y:
    mov ax,[bp-4]
    cmp ax,[cs:clip_height]
    jae .next_row
    imul ax,[cs:stride]
    push bx
    mov bx,ax
    mov si,[bp-2]
    mov cx,[bp-8]
.pixel:
    cmp si,[cs:clip_width]
    jae .clipped
    cmp word [cs:stride],320
    je .screen_pixel
    shl dx,1
    jnc .next_pixel
    mov al,[bp-10]
    mov [es:bx+si],al
    cmp byte [cs:shadow],0
    jne .next_pixel
    test dh,0x80                 ; do not shade the next foreground pixel
    jnz .next_pixel
    mov ax,si
    inc ax
    cmp ax,[cs:clip_width]
    jae .next_pixel
    and byte [es:bx+si+1],0
    jmp short .next_pixel
.screen_pixel:
    and byte [es:bx+si],0xfe
    shl dx,1
    jnc .next_pixel
    or byte [es:bx+si],1
    jmp short .next_pixel
.clipped:
    shl dx,1
.next_pixel:
    inc si
    loop .pixel
    pop bx
.next_row:
    inc word [bp-4]
    dec word [bp-6]
    jnz .row
    mov sp,bp
    popa
    ret

mission:
    mov byte [0xc440],0x11
    mov si,VECTOR_MISSION
    jmp short vector
copyright:
    mov dx,0x1a54
    mov bp,0x27f9
    sar dx,cl
    sar bp,cl
    mov byte [0xc440],0x18
    mov si,VECTOR_COPYRIGHT
    jmp short vector
system_title:
    mov cx,[0x92da]
    cmp cl,4
    ja .skip
    mov dx,0xd80a
    mov bp,0xd7ee
    sar dx,cl
    sar bp,cl
    mov byte [0xc440],0x18
    mov si,VECTOR_SYSTEM
    jmp short vector
.skip:
    retf
vector:
    pusha
    push es
    push fs
    push gs
    push word [COLOR]
    push word [LINE]
    push word [START_X]
    push word [BOLD]
    mov ax,[cs:game_base]
    add ax,0x1bba
    mov es,ax
    call surface
    mov byte [cs:shadow],0xff
    mov byte [cs:vector_mode],1
    mov byte [cs:compact_cjk],0
    mov byte [cs:line_cjk],1
    mov word [BOLD],0
    movzx ax,byte [0xc440]
    mov [COLOR],ax
    add dx,[0x92dc]                ; original signed map pan
    add bp,[0x92de]
    cmp si,VECTOR_MISSION
    jne .check_y
    add dx,14                     ; center the heading in the initial map view
    sub bp,6
.check_y:
    cmp bp,-40
    jl .restore
    cmp bp,[cs:clip_height]
    jge .restore
    imul bp,160
    mov [LINE],bp
    mov [START_X],dx
    mov di,bp
    add di,dx
    mov fs,[cs:zhres_seg]
    push fs
    pop gs
    mov bx,si
    shl bx,1
    mov si,[fs:bx+RESOURCE_HEADER]
    call stream
.restore:
    mov byte [cs:vector_mode],0
    pop word [BOLD]
    pop word [START_X]
    pop word [LINE]
    pop word [COLOR]
    pop gs
    pop fs
    pop es
    popa
    retf

; Far pointer uses a normal original-code trampoline for A955's near ABI.
numeric_gate dw 0xa7c5, GAME_SEGMENT
disk_gui_gate dw 0xa80c, GAME_SEGMENT

shop_gate:
    push ax
    push bx
    mov al,86
    mov bx,[0x8d05]
    cmp bx,1
    jne .material
    mov al,84
.material:
    cmp bx,5
    jne .grade
    mov al,84
.grade:
    cmp bx,6
    jne .done
    mov al,84
.done:
    cmp dl,al
    pop bx
    pop ax
    retf

shop_home:
    xor bx,bx
    cmp dl,113
    jb .done
    mov al,dl
    sub al,113
    xor ah,ah
    mov bl,10
    div bl
    xor bx,bx
    cmp al,4
    jae .done
    mov bl,al
    inc bx
.done:
    test bx,bx
    retf

list_row:
    mov al,dl
    sub al,84
    xor ah,ah
    mov bl,9
    div bl
    movzx bx,al
    retf

material_row:
grade_row:
    mov al,dl
    sub al,84
    xor ah,ah
    mov bl,10
    div bl
    movzx bx,al
    cmp cx,104
    retf

skills_row:
    mov al,dl
    sub al,64
    jb .invalid
    xor ah,ah
    mov dl,11
    div dl
    cmp al,5
    jae .invalid
    cmp ah,10
    jae .invalid
    mov dl,al
    clc
    retf
.invalid:
    stc
    retf

skip_row:
    cmp word [0x8d41],0
    je .invalid
    cmp dl,138
    jb .invalid
    cmp dl,147
    cmc
    retf
.invalid:
    stc
    retf

; CF=1 outside either action; ZF=1 is confirm, ZF=0 is cancel.
skill_confirm:
    cmp dl,81
    jb .invalid
    cmp dl,91
    jb .confirm
    cmp dl,94
    jb .invalid
    cmp dl,104
    jae .invalid
    test dl,dl
    retf
.confirm:
    cmp dl,dl
    retf
.invalid:
    stc
    retf

remember_disk_page:
    cmp si,0xa7fe+3
    je .remember
    cmp si,0xa85c+3
    je .remember
    cmp si,0xa8b4+3
    je .remember
    cmp si,0xa8fa+3
    je .remember
    cmp si,0xa931+3
    je .remember
    cmp si,0xa971+3
    jne .done
.remember:
    mov [cs:disk_page],si
    sub word [cs:disk_page],3
.done:
    ret

; Replace the old dividers in disk dialogs and shop action bands.
; The original frame, icon and heading area remain in the background.
panel_rules:
    cmp word [cs:stride],160
    jne .skip
    pushf
    pusha
    cmp si,0xa7fe+3
    je .slots
    cmp si,0xa85c+3
    je .slots
    mov bx,.format_rules
    mov bp,41
    mov dx,62
    cmp si,0xa8b4+3
    je .disk
    mov bx,.confirm_rules
    xor dx,dx
    cmp si,0xa8fa+3
    je .disk
    cmp si,0xa931+3
    je .disk
    cmp si,0xa971+3
    je .disk
    cmp si,0xabf1+3
    je .shop_home
    cmp si,0xac69+3
    je .shop_list
    cmp si,0xad51+3
    je .shop_models
    jmp .done
.slots:
    mov bx,.slot_rules
    mov bp,35
    mov dx,89
.disk:
    movzx ax,byte [cs:bx]
    inc bx
    imul di,ax,160
    sub di,160 * MENU_BLIT_Y_OFFSET - 2
.disk_row:
    mov cx,140
    push ax
    cmp al,[cs:bx]
    mov al,4
    jne .disk_fill
    mov al,5
    inc bx
.disk_fill:
    rep stosb
    pop ax
    cmp ax,bp
    jb .disk_next
    cmp ax,dx
    jae .disk_next
    mov word [es:di-71],0x0305 ; X71 and X72 between the columns
.disk_next:
    add di,20
    inc ax
    cmp ax,113
    jb .disk_row
    jmp short .done
.slot_rules db 31,34,45,56,67,78,89,100,101,0xff
.format_rules db 30,40,51,62,75,0xff
.confirm_rules db 30,40,51,54,65,0xff
.shop_home:
    mov dx,58
    mov bp,10
    mov bx,102
    jmp short .paint
.shop_list:
    mov dx,29
    mov bp,9
    mov bx,92
    jmp short .paint
.shop_models:
    mov ax,[0x8d05]
    mov dx,29
    mov bp,10
    mov bx,79
    cmp ax,5
    je .paint
    mov bx,69
    cmp ax,6
    jne .done
.paint:
    mov ax,dx
    imul di,ax,160
    add di,2
    xor si,si
.row:
    cmp ax,bx
    jae .done
    push ax
    mov cx,140
    mov al,4
    test si,si
    jnz .fill
    mov al,5
.fill:
    rep stosb
    add di,20
    pop ax
    inc ax
    inc si
    cmp si,bp
    jb .row
    xor si,si
    jmp short .row
.done:
    popa
    popf
.skip:
    ret

; A04A still handles polling, button state and outer X bounds.
; CF means retry the click. DL is a row code, CL is 0/1 for the column.
disk_click:
    push si
    mov si,[cs:disk_page]
    cmp si,0xa85c
    je .slots
    cmp si,0xa7fe
    je .slots
    cmp si,0xa8b4
    je .format
    cmp dl,93
    jb .invalid
    cmp dl,103
    jb .confirm
    cmp dl,107
    jb .invalid
    cmp dl,117
    jae .invalid
    mov dl,2
    jmp .column
.confirm:
    xor dl,dl                    ; 9EDD/9F70 accept row zero
    jmp .column
.format:
    cmp dl,93
    jb .invalid
    cmp dl,103
    jb .drive0
    cmp dl,104
    jb .invalid
    cmp dl,114
    jb .drive1
    cmp dl,116
    jb .invalid
    cmp dl,127
    jae .invalid
    mov dl,2
    jmp .column
.drive0:
    xor dl,dl
    jmp short .split_column
.drive1:
    mov dl,1
    jmp short .split_column
.slots:
    cmp dl,87
    jb .invalid
    cmp dl,142
    jae .bottom
    mov al,dl
    sub al,87
    xor ah,ah
    mov dl,11
    div dl
    cmp ah,10
    jae .invalid
    mov dl,al
    jmp short .split_column
.bottom:
    cmp dl,152
    jae .cancel
    cmp si,0xa85c
    jne .invalid
    mov dl,5
    jmp .column
.cancel:
    cmp dl,154
    jb .invalid
    cmp dl,165
    jae .invalid
    cmp cx,105
    jb .invalid
    cmp cx,173
    ja .invalid
    mov dl,6                      ; 9E8B and 9F41 both use row six to cancel
    jmp .column
.split_column:
    cmp cx,34
    jb .invalid
    cmp cx,103
    jb .column
    cmp cx,105
    jb .invalid
    cmp cx,173
    ja .invalid
.column:
    xor ax,ax
    cmp cx,104
    setae al
    mov cl,al
    pop si
    clc
    retf
.invalid:
    pop si
    stc
    retf

; DOS has one mounted game directory and no DF floppy formatting backend.
; Run both original format dialogs and return the game's main-disk status.
disk_format:
    mov si,0xa8b4                ; drive selection
    call .dialog
    jz .done
    cmp dl,2
    jae .done
    add cl,cl
    add cl,dl
    mov [cs:format_drive],cl
    mov si,0xa8fa                ; confirm the selected drive
    call .dialog
    jz .done
    test dl,dl
    jnz .done
    mov word [0x8d6d],-20        ; cannot format the master disk
.done:
    retf
.dialog:
    mov bx,0x12
    xor cx,cx
    mov ax,2
    call far [cs:disk_gui_gate]
    ret

%ifdef TRAINER
%include "cappo_trainer.inc"
%endif
code_end:
