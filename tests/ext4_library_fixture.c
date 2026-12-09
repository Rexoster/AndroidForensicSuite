/* Original test-only fixture generator. Uses libext2fs to create a disposable image. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ext2fs/ext2fs.h>
#include <com_err.h>
static void ck(errcode_t e,const char *s){if(e){fprintf(stderr,"%s: %s\n",s,error_message(e));exit(1);}}
int main(int argc,char **argv){
 if(argc!=2 && argc!=3)return 2;
 struct ext2_super_block p={0}; ext2_filsys fs; ext2_ino_t ino; struct ext2_inode in={0}; ext2_file_t f; unsigned written; unsigned char data[8192];
 p.s_blocks_count=8192; p.s_inodes_count=1024; p.s_log_block_size=2; p.s_rev_level=EXT2_DYNAMIC_REV; p.s_inode_size=256; p.s_first_ino=11;
 p.s_feature_incompat=EXT3_FEATURE_INCOMPAT_EXTENTS|EXT2_FEATURE_INCOMPAT_FILETYPE|EXT4_FEATURE_INCOMPAT_64BIT;
 p.s_feature_ro_compat=EXT4_FEATURE_RO_COMPAT_METADATA_CSUM; p.s_desc_size=64; p.s_checksum_type=1; for(int i=0;i<16;i++)p.s_uuid[i]=i+1;
 ck(ext2fs_initialize(argv[1],EXT2_FLAG_64BITS,&p,unix_io_manager,&fs),"init");
 fs->super->s_checksum_type=1; for(int i=0;i<16;i++)fs->super->s_uuid[i]=i+1; ext2fs_init_csum_seed(fs); ext2fs_mark_super_dirty(fs);
 ck(ext2fs_allocate_tables(fs),"tables");
 ck(ext2fs_mkdir(fs,EXT2_ROOT_INO,EXT2_ROOT_INO,NULL),"root");
 for(int i=1;i<11;i++)if(i!=EXT2_ROOT_INO)ext2fs_inode_alloc_stats2(fs,i,1,0);
 ck(ext2fs_new_inode(fs,EXT2_ROOT_INO,0100644,0,&ino),"inode");
 in.i_mode=0100644; in.i_links_count=1; in.i_flags=EXT4_EXTENTS_FL;
 struct ext3_extent_header *eh=(void*)in.i_block; eh->eh_magic=EXT3_EXT_MAGIC; eh->eh_max=4;
 ck(ext2fs_write_new_inode(fs,ino,&in),"write inode"); ext2fs_inode_alloc_stats2(fs,ino,1,0);
 ck(ext2fs_link(fs,EXT2_ROOT_INO,"test.bin",ino,EXT2_FT_REG_FILE),"link");
 for(int i=0;i<sizeof(data);i++)data[i]=i%251;
 ck(ext2fs_file_open(fs,ino,EXT2_FILE_WRITE,&f),"open");
 if(argc==3) { ck(ext2fs_file_set_size2(f,sizeof(data)),"sparse size"); }
 else { ck(ext2fs_file_write(f,data,sizeof(data),&written),"write"); if(written!=sizeof(data))return 3; }
 ck(ext2fs_file_close(f),"file close");
 ck(ext2fs_close(fs),"close"); printf("%u\n",ino);return 0;
}
